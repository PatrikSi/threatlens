#!/usr/bin/env python3
"""Take one fresh backup and run only the isolated recovery drill against it."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import FrameType

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # Also works under systemd's python3 -I.
from recovery_journal import JournalError, _secure_directory
from recovery_manifest import RecoveryMetadataError, _validated_manifest

MAX_OUTPUT = 256 * 1024
STATE_FILE = "scheduled-drill.json"
BACKUP_NAME = re.compile(r"threatlens-postgresql-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
RECEIPT = re.compile(
    rb"RESTORE_DRILL_STATUS=passed\nARCHIVE_SHA256=([0-9a-f]{64})\n"
    rb"ALEMBIC_REVISION=([a-zA-Z0-9_]{1,128}(?:,[a-zA-Z0-9_]{1,128}){0,7})\n"
    rb"TABLE_COUNT=([1-9][0-9]{0,8})\n"
)


class Refused(Exception):
    """Only fixed diagnostic codes are safe to publish."""

    def __init__(self, reason: str, code: int = 4) -> None:
        super().__init__(reason)
        self.reason, self.code = reason, code


def _check_path(path: Path) -> None:
    if (not path.is_absolute() or path == Path("/") or path.resolve(strict=True) != path
            or any(c in str(path) for c in ":\r\n")):
        raise Refused("unsafe_path", 3)


def _preflight(args: argparse.Namespace) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", args.project_name):
        raise Refused("invalid_project", 3)
    if not 60 <= args.timeout_seconds <= 86400:
        raise Refused("invalid_timeout", 3)
    for path in (args.env_file, *args.compose_file):
        _check_path(path)
        if not path.is_file() or not os.access(path, os.R_OK):
            raise Refused("invalid_input", 3)
    for path in (args.output_dir, args.journal_dir):
        _check_path(path)
        _secure_directory(path)
    if args.output_dir == args.journal_dir:
        raise Refused("shared_directory", 3)


def _publish(path: Path, result: dict[str, object]) -> None:
    payload = json.dumps(result, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
            descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temp.unlink(missing_ok=True)
    print(payload, end="", flush=True)


def _check_previous(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                or info.st_uid != os.geteuid() or info.st_size > 8192):
            raise Refused("unsafe_previous_status", 7)
        data = json.loads(handle.read(8193))
        if (not isinstance(data, dict) or data.get("schema_version") != 1
                or data.get("kind") != "isolated_restore_drill" or data.get("status") not in ("passed", "failed")):
            raise Refused("review_interrupted_run", 7)


def _cancel(_signum: int, _frame: FrameType | None) -> None:
    raise InterruptedError


def _stop(child: subprocess.Popen[bytes]) -> None:
    # Let the utility's EXIT trap clean up the exact resources it created.
    try:
        os.killpg(child.pid, signal.SIGTERM)
        child.wait(timeout=45)
    except ProcessLookupError:
        pass
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait(timeout=5)


def _execute(args: argparse.Namespace, command: list[str], deadline: float) -> bytes:
    active = args.journal_dir / "active"
    if active.exists() or active.is_symlink():
        raise Refused("review_active_recovery_journal", 7)
    if time.monotonic() >= deadline:
        raise TimeoutError
    # No inherited shell hooks, remote Docker context, project, secret overrides,
    # recovery options, custom quarantine hook or untrusted command fragments.
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "DOCKER_HOST": "unix:///var/run/docker.sock",
        "THREATLENS_COMPOSE_FILE": ":".join(map(str, args.compose_file)),
    }
    invocation = [
        str(HERE / "threatlens-recovery.sh"), "--project-name", args.project_name,
        "--env-file", str(args.env_file), "--journal-dir", str(args.journal_dir), *command,
    ]
    with subprocess.Popen(
        invocation, start_new_session=True, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as child:
        try:
            assert child.stdout is not None
            output = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TimeoutError
                    chunk = os.read(child.stdout.fileno(), 16384)
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output) > MAX_OUTPUT:
                        raise Refused("excessive_output")
            status = child.wait(timeout=max(0.0, deadline - time.monotonic()))
            if status != 0:
                raise Refused("utility_failed", status if 2 <= status <= 7 else 1)
            return bytes(output)
        except BaseException:
            if child.returncode is None:
                _stop(child)
            raise


def _new_backup(output: bytes, root: Path, started: datetime) -> tuple[Path, str]:
    backup = Path(os.fsdecode(output.removesuffix(b"\n")))
    if backup.parent != root or not BACKUP_NAME.fullmatch(backup.name):
        raise Refused("invalid_backup_result")
    _secure_directory(backup)
    # The utility checksums the archive on both sides of this handoff. Bind
    # the final receipt to the manifest produced by this invocation.
    _, manifest = _validated_manifest(str(backup))
    snapshot = datetime.fromisoformat(manifest["snapshot_time_utc"][:-1] + "+00:00")
    skew = timedelta(minutes=5)
    if not started - skew <= snapshot <= datetime.now(timezone.utc) + skew:
        raise Refused("unexpected_snapshot_time")
    return backup, manifest["archive"]["sha256"]


def _read_receipt(output: bytes, expected: str) -> tuple[str, int]:
    # The packaged API may print migration messages before the final receipt.
    prefix, marker, tail = output.partition(b"RESTORE_DRILL_STATUS=")
    receipt = RECEIPT.fullmatch(marker + tail)
    if (not receipt or (prefix and not prefix.endswith(b"\n"))
            or receipt[1].decode("ascii") != expected):
        raise Refused("invalid_drill_receipt")
    return receipt[2].decode("ascii"), int(receipt[3])


def _run(args: argparse.Namespace) -> int:
    path = args.journal_dir / STATE_FILE
    _check_previous(path)
    started, clock = datetime.now(timezone.utc), time.monotonic()
    deadline = clock + args.timeout_seconds
    result: dict[str, object] = {
        "schema_version": 1, "kind": "isolated_restore_drill", "run_id": str(uuid.uuid4()),
        "started_at": started.isoformat(), "status": "running", "phase": "backup",
    }
    _publish(path, result)
    try:
        output = _execute(args, ["backup", "--output-dir", str(args.output_dir)], deadline)
        backup, digest = _new_backup(output, args.output_dir, started)
        result.update(phase="drill", archive_sha256=digest)
        _publish(path, result)
        output = _execute(args, ["drill", "--backup", str(backup)], deadline)
        revision, tables = _read_receipt(output, digest)
        result.update(status="passed", alembic_revision=revision, table_count=tables)
        code = 0
    except Refused as exc:
        result.update(status="failed", reason=exc.reason)
        code = exc.code
    except (TimeoutError, subprocess.TimeoutExpired):
        result.update(status="failed", reason="timeout")
        code = 124
    except InterruptedError:
        result.update(status="failed", reason="interrupted")
        code = 130
    except (OSError, ValueError, RecursionError, JournalError, RecoveryMetadataError):
        result.update(status="failed", reason="invalid_input_or_io_failure")
        code = 3
    result.update(exit_code=code, finished_at=datetime.now(timezone.utc).isoformat(),
                  duration_seconds=round(time.monotonic() - clock, 3))
    _publish(path, result)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--compose-file", required=True, action="append", type=Path)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--journal-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    args = parser.parse_args()
    os.umask(0o077)
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, _cancel)
    try:
        _preflight(args)
        # One scheduled pair per journal root. The recovery utility retains
        # its separate per-command operation.lock for manual operations.
        fd = os.open(args.journal_dir, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Refused("scheduled_drill_busy", 7) from None
            return _run(args)
        finally:
            os.close(fd)
    except Refused as exc:
        print(f"Scheduled drill refused ({exc.reason})", file=sys.stderr)
        return exc.code
    except (OSError, RuntimeError, ValueError, JournalError):
        print("Scheduled drill failed during preflight or evidence publication", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
