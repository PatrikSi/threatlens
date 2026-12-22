"""Non-destructive schedule checks using the recovery suite's fake Docker CLI."""
from __future__ import annotations

import fcntl
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.recovery import scheduled_drill as drill
from tests.recovery.test_recovery_shell import FAKE_DOCKER


class ScheduledDrillTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.backups = self.root / "private backups"
        self.journal = self.root / "journal"
        self.docker = self.root / "docker"
        self.log = self.root / "docker.log"
        self.state = self.journal / drill.STATE_FILE
        for directory in (self.backups, self.journal):
            directory.mkdir(mode=0o700)
        self.env = self.root / "compose.env"
        self.env.write_text("POSTGRES_PASSWORD=not-logged\n", encoding="utf-8")
        self.compose = self.root / "compose.yml"
        self.compose.write_text("services: {}\n", encoding="utf-8")
        self.invocation = [
            sys.executable, "-I", "-B", str(drill.HERE / "scheduled_drill.py"),
            "--env-file", str(self.env), "--compose-file", str(self.compose),
            "--project-name", "threatlens-test", "--journal-dir", str(self.journal),
            "--output-dir", str(self.backups),
        ]
        self.environ = {
            "PATH": f"{self.root}:/usr/bin:/bin",
            "DOCKER_HOST": "tcp://invalid",
            "THREATLENS_COMPOSE_FILE": "invalid",
            "THREATLENS_POST_RESTORE_HOOK": "invalid",
            "THREATLENS_APP_VERSION": "not-logged",
        }
        self._fixture()

    def _fixture(self, settings: str = "", *, stale: bool = False) -> None:
        docker = FAKE_DOCKER.replace(
            "set -eu",
            "set -eu\n"
            '[[ "$DOCKER_HOST" == "unix:///var/run/docker.sock" ]] || exit 98\n'
            '[[ -z "${THREATLENS_POST_RESTORE_HOOK:-}${THREATLENS_APP_VERSION:-}" ]] || exit 97\n'
            "echo 'not-logged' >&2\n"
            f"FAKE_DOCKER_LOG={shlex.quote(str(self.log))}\n{settings}\n",
            1,
        )
        snapshot = "1970-01-01T00:00:00Z" if stale else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.docker.write_text(docker.replace("2026-08-27T12:00:00Z", snapshot), encoding="utf-8")
        self.docker.chmod(0o700)

    def _run(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.invocation, *extra], capture_output=True, text=True, check=False, timeout=30, env=self.environ,
        )

    def test_scheduled_backup_and_isolated_drill_through_both_real_scripts(self) -> None:
        override = self.root / "override.yml"
        override.write_text("services: {}\n", encoding="utf-8")
        result = self._run("--compose-file", str(override))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([e["status"] for e in events], ["running", "running", "passed"])
        self.assertEqual([e["phase"] for e in events], ["backup", "drill", "drill"])
        self.assertEqual(len({e["run_id"] for e in events}), 1)
        self.assertEqual(json.loads(self.state.read_text()), events[-1])
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)
        self.assertEqual(events[-1]["kind"], "isolated_restore_drill")
        self.assertEqual(events[-1]["table_count"], 42)
        self.assertEqual(events[-1]["alembic_revision"], "0056_report_task_lineage")
        [manifest] = self.backups.glob("*/manifest.json")
        self.assertEqual(events[-1]["archive_sha256"], json.loads(manifest.read_text())["archive"]["sha256"])
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        self.assertNotIn("not-logged", result.stdout + result.stderr)
        calls = self.log.read_text()
        self.assertIn(f"-f {self.compose} -f {override}", calls)
        self.assertIn("network create --internal", calls)
        self.assertIn("threatlens-recovery-pg-", calls)
        self.assertIn("THREATLENS_RECOVERY_DATABASE_NAME=threatlens_restore_drill", calls)
        self.assertIn("volume rm", calls)
        self.assertIn("network rm", calls)
        for forbidden in ("DROP DATABASE", "FLUSHDB", "stop api", "compose down"):
            self.assertNotIn(forbidden, calls)

    def test_failed_or_stale_backup_never_drills_an_older_archive(self) -> None:
        old = self.backups / "threatlens-postgresql-19700101T000000Z-00000000"
        old.mkdir(mode=0o700)
        for stale in (False, True):
            with self.subTest(stale=stale):
                self._fixture("" if stale else "FAKE_BACKUP_EXIT=1", stale=stale)
                result = self._run()
                self.assertEqual(result.returncode, 4 if stale else 5, result.stdout + result.stderr)
                evidence = json.loads(self.state.read_text())
                self.assertEqual(evidence["phase"], "backup")
                self.assertEqual(evidence["status"], "failed")
                self.assertNotIn("network create", self.log.read_text())
                self.assertTrue(old.exists())

    def test_failed_drill_retains_backup_and_reports_failure(self) -> None:
        self._fixture("FAKE_APP_SMOKE_EXIT=3")
        result = self._run()
        self.assertEqual(result.returncode, 6, result.stdout + result.stderr)
        evidence = json.loads(self.state.read_text())
        self.assertEqual((evidence["phase"], evidence["status"]), ("drill", "failed"))
        self.assertNotIn("not-logged", result.stdout + result.stderr)
        self.assertEqual(len(list(self.backups.glob("*/database.dump"))), 1)
        self.assertIn("volume rm", self.log.read_text())

    def test_overlapping_run_preserves_in_progress_evidence(self) -> None:
        fd = os.open(self.journal, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self._run()
            self.assertEqual(result.returncode, 7)
            self.assertIn("scheduled_drill_busy", result.stderr)
            self.assertFalse(self.state.exists())
            self.assertFalse(self.log.exists())
        finally:
            os.close(fd)

    def test_unreconciled_restore_or_crash_left_schedule_blocks_automation(self) -> None:
        (self.journal / "active").mkdir()
        result = self._run()
        self.assertEqual(result.returncode, 7)
        self.assertIn("review_active_recovery_journal", result.stdout)
        (self.journal / "active").rmdir()
        previous = json.loads(self.state.read_text())
        previous["status"] = "running"
        self.state.write_text(json.dumps(previous))
        result = self._run()
        self.assertEqual(result.returncode, 7)
        self.assertIn("review_interrupted_run", result.stderr)
        self.assertEqual(json.loads(self.state.read_text()), previous)
        self.assertFalse(self.log.exists())

    def test_unsafe_inputs_are_refused_before_any_docker_command(self) -> None:
        alias = self.root / "link"
        alias.symlink_to(self.backups)
        for options in (
            ["restore"], ["--acknowledge-data-loss"], ["--quarantine-hook", str(self.docker)],
            ["--acknowledge-encryption-key-mismatch"], ["--output-dir", str(alias)],
            ["--output-dir", "relative"], ["--output-dir", str(self.journal)], ["--timeout-seconds", "0"],
            ["--compose-file", str(self.root / "file:override")], ["--project-name", "bad project"],
        ):
            with self.subTest(options=options):
                self.assertNotEqual(self._run(*options).returncode, 0)
        self.backups.chmod(0o755)
        self.assertNotEqual(self._run().returncode, 0)
        self.backups.chmod(0o700)
        self.state.symlink_to(self.env)
        self.assertNotEqual(self._run().returncode, 0)
        self.assertIn("not-logged", self.env.read_text())
        self.assertFalse(self.log.exists())

    def test_ambiguous_or_mismatched_drill_receipts_never_pass(self) -> None:
        digest = "a" * 64
        valid = f"RESTORE_DRILL_STATUS=passed\nARCHIVE_SHA256={digest}\nALEMBIC_REVISION=head\nTABLE_COUNT=9\n"
        self.assertEqual(drill._read_receipt(("probe output\n" + valid).encode(), digest), ("head", 9))
        for output in ("", valid + valid, valid.replace(digest, "b" * 64), valid[:-2], valid.replace("=9", "=0")):
            with self.assertRaises(drill.Refused):
                drill._read_receipt(output.encode(), digest)

    def test_output_budget_and_monotonic_deadline_stop_a_local_stub(self) -> None:
        stub = self.root / "threatlens-recovery.sh"
        args = Namespace(journal_dir=self.journal, project_name="test", compose_file=[self.compose], env_file=self.env)
        with patch.object(drill, "HERE", self.root):
            for command, error in (("exec sleep 30", TimeoutError), ("yes synthetic", drill.Refused)):
                stub.write_text(f"#!/bin/sh\n{command}\n")
                stub.chmod(0o700)
                with self.assertRaises(error):
                    drill._execute(args, ["backup"], time.monotonic() + 1)

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd validation unavailable")
    def test_example_units_parse(self) -> None:
        examples = drill.HERE.parent / "operations" / "examples"
        units = [str(examples / f"threatlens-recovery-drill.{extension}") for extension in ("service", "timer")]
        result = subprocess.run(["systemd-analyze", "verify", *units], capture_output=True, text=True, check=False, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
