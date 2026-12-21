#!/usr/bin/env python3
"""Qualify infrastructure images using only uniquely owned, isolated test volumes.

No published service, existing volume, host port or external provider is used.
PostgreSQL retains identical server bytes. Redis qualifies the pinned Alpine to
official Bookworm transition within one patch, including group ownership changes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import signal
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from operations.qualification_runtime import require_local_docker
from redis_launcher import (
    command as redis_command,
    image_reference as vendor_redis_reference,
    previous_reference as previous_redis_reference,
)
from security.external_redis import UpstreamRegistry, bind_local_image, dependency

SERVER_VERSIONS = {"postgres": "16.16", "redis": "7.4.12"}
POSTGRES_PAYLOAD = {"markers": [1], "records": [[1, "retained-one"], [2, "retained-two"], [3, "retained-three"]]}
MAINTAINED_POSTGRES_PAYLOAD = {"markers": [1], "records": [[1, "retained-one"], [2, "retained-two"], [3, "maintained-three"]]}


def image_reference(value: str, component: str, *, upstream: bool) -> str:
    if not upstream and component != "postgres":
        raise ValueError("Only PostgreSQL is a ThreatLens-owned infrastructure image")
    repository = rf"(?:docker\.io/library/)?{component}" if upstream else rf"(?:ghcr\.io/patriksi/)?threatlens-{component}"
    tag = r":[A-Za-z0-9_][A-Za-z0-9_.-]*"
    if not re.fullmatch(repository + rf"(?:{tag}|(?:{tag})?@sha256:[a-f0-9]{{64}})", value):
        raise ValueError("An explicit supported infrastructure image reference is required")
    return value


def process_identity(status: str, *, legacy_root=False) -> dict:
    fields = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
    uid, gid = fields.get("Uid", "").split(), fields.get("Gid", "").split()
    groups = fields.get("Groups", "").split()
    expected_capabilities = "00000000000000cb" if legacy_root else "0000000000000000"
    if (len(uid) != 4 or len(gid) != 4 or not all(value.isdecimal() for value in [*uid, *gid])
            or len(set(uid)) != 1 or len(set(gid)) != 1 or (int(uid[0]) == 0) != legacy_root
            or (int(gid[0]) == 0) != legacy_root
            or any(not value.isdecimal() or int(value) == 0 and not legacy_root for value in groups)
            or fields.get("CapEff", "").strip() != expected_capabilities
            or fields.get("NoNewPrivs", "").strip() != "1"):
        raise ValueError("Infrastructure process lacks the required unprivileged boundary")
    return {"uid": int(uid[0]), "gid": int(gid[0]), "effective_capabilities": int(expected_capabilities, 16),
        "no_new_privileges": True, "legacy_root_fixture": legacy_root,
        "supplementary_groups": [int(value) for value in groups]}


class Qualification:
    def __init__(self, directory: Path, *, platform: str, app_version: str, revision: str | None = None):
        self.directory, self.platform, self.app_version = directory, platform, app_version
        self.revision = revision
        self.run_id = uuid.uuid4().hex
        self.label = f"threatlens.infrastructure.run={self.run_id}"
        self.environment = require_local_docker()
        password = secrets.token_urlsafe(32)
        self.environment.update(POSTGRES_USER="qualification", POSTGRES_DB="qualification",
            POSTGRES_PASSWORD=password, PGPASSWORD=password,
            REDIS_PASSWORD=password + '$literal-"quote"-\\-# space\nUTF8-☃',
            REDISCLI_AUTH=password + '$literal-"quote"-\\-# space\nUTF8-☃')
        self.summary = {"schema_version": 1, "status": "failed", "production_qualified": False,
            "scope": "Owned synthetic same-patch image transitions; no retained deployment repair or capacity claim",
            "platform": platform, "app_version": app_version, "ownership_label": self.label,
            "expected_revision": revision, "tool_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "images": {}, "checks": [], "cleanup": {"status": "not_attempted"}}

    def docker(self, *arguments: str, data: bytes | None = None, timeout=60, check=True):
        result = subprocess.run(["docker", *arguments], input=data, capture_output=True,
            env=self.environment, timeout=timeout, check=False)
        if check and result.returncode:
            # Docker/server output can contain credentials. Retain only the
            # fixed operation category, never command arguments or raw output.
            self.summary["failed_operation"] = arguments[0]
            raise RuntimeError(f"Owned infrastructure operation {arguments[0]} failed")
        return result

    def text(self, *arguments, **kwargs):
        return self.docker(*arguments, **kwargs).stdout.decode().strip()

    def observe_image(self, image: str, *, maintained: bool, vendor_redis=False):
        inspected = self.docker("image", "inspect", image, check=False)
        if inspected.returncode:
            self.docker("pull", "--platform", self.platform, image, timeout=240)
            inspected = self.docker("image", "inspect", image)
        row = json.loads(inspected.stdout)[0]
        if (row["Os"], row["Architecture"]) != tuple(self.platform.split("/")):
            raise ValueError("Image does not match the requested platform")
        labels = row["Config"].get("Labels") or {}
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", row.get("Id", "")):
            raise ValueError("Inspected image lacks its immutable Docker identity")
        vendor, binding = None, None
        if vendor_redis:
            vendor_redis_reference(image, self.platform)
            vendor = UpstreamRegistry().resolve(dependency(), self.platform).subject
            binding = bind_local_image(row, vendor)
            if labels.get("io.threatlens.component") or str(labels.get("org.opencontainers.image.title", "")).startswith("ThreatLens "):
                raise ValueError("Redis vendor image cannot be relabeled as a ThreatLens image")
        if maintained and not vendor_redis and labels.get("org.opencontainers.image.version") != self.app_version:
            raise ValueError("Maintained image does not match the required release version")
        if maintained and not vendor_redis and self.revision and labels.get("org.opencontainers.image.revision") != self.revision:
            raise ValueError("Maintained image does not match the required source revision")
        self.summary["images"][image] = {"image_id": row["Id"], "repo_digests": row.get("RepoDigests", []),
            "revision": labels.get("org.opencontainers.image.revision"), "platform": self.platform,
            "vendor_subject": vendor, "vendor_local_binding": binding}
        return row["Config"]

    def volume(self, role: str):
        name = f"tl-infrastructure-{self.run_id}-{role}"
        self.docker("volume", "create", "--label", self.label, name)
        return name

    def start(self, role: str, image: str, volume: str, component: str, *, seed=False, maintained=False):
        # Pin every start to the inspected bytes, even if a local tag changes
        # between inspection and creation.
        image_id = self.summary["images"][image]["image_id"]
        self.summary["active_case"] = role
        name = f"tl-infrastructure-{self.run_id}-{role}"
        common = ["run", "--detach", "--name", name, "--label", self.label,
            "--platform", self.platform, "--network", "none", "--read-only",
            "--cap-drop", "ALL", "--cap-add", "CHOWN", "--cap-add", "FOWNER",
            "--cap-add", "DAC_OVERRIDE", "--cap-add", "SETGID", "--cap-add", "SETUID",
            "--security-opt", "no-new-privileges:true", "--cpus", ".5",
            "--memory", "1g", "--memory-swap", "1g", "--pids-limit", "256",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m,mode=1777"]
        if component == "postgres":
            common += ["--tmpfs", "/var/run/postgresql:rw,noexec,nosuid,size=16m,mode=1777",
                "--env", "POSTGRES_USER", "--env", "POSTGRES_DB", "--env", "POSTGRES_PASSWORD",
                "--mount", f"type=volume,src={volume},dst=/var/lib/postgresql/data"]
            if seed:
                source = self.directory / "seed.sql"
                source.write_text("CREATE TABLE qualification_marker (id integer PRIMARY KEY);\n"
                    "INSERT INTO qualification_marker VALUES (1);\n"
                    "CREATE TABLE qualification_records (id integer PRIMARY KEY, value text NOT NULL);\n"
                    "INSERT INTO qualification_records VALUES (1,'retained-one'),(2,'retained-two'),(3,'retained-three');\n")
                source.chmod(0o644)
                common += ["--mount", f"type=bind,src={source},dst=/docker-entrypoint-initdb.d/99-qualification.sql,readonly"]
            command = []
        else:
            common += ["--env", "REDIS_PASSWORD", "--mount", f"type=volume,src={volume},dst=/data"]
            if role == "redis-0":
                # Reproduce the old project command, including root-owned AOF
                # files, to prove the corrected privilege drop can adopt them.
                command = ["sh", "-c", 'exec redis-server --appendonly yes --requirepass "$REDIS_PASSWORD"']
            else:
                command = redis_command()
        self.docker(*common, image_id, *command)
        if json.loads(self.text("inspect", name))[0]["Image"] != image_id:
            raise ValueError("Started container does not match the observed image")
        self.wait_ready(name, component)
        return name

    def pg(self, name, query=None, *, command=None, data=None):
        arguments = command or ["psql", "--no-psqlrc", "--host", "127.0.0.1",
            "--username", "qualification", "--dbname", "qualification", "--set", "ON_ERROR_STOP=1",
            "--tuples-only", "--no-align", "--command", query]
        return self.docker("exec", "--interactive", "--env", "PGPASSWORD", name, *arguments, data=data)

    def redis(self, name, *arguments, authenticated=True, check=True):
        options = ["--env", "REDISCLI_AUTH"] if authenticated else []
        return self.docker("exec", *options, name, "redis-cli", "--raw", *arguments, check=check)

    def maintained_redis_write(self, name):
        # WAITAOF fences preceding writes only on the same connection. Separate
        # redis-cli invocations would acknowledge an unrelated empty offset.
        result = self.docker("exec", "--interactive", "--env", "REDISCLI_AUTH", name, "redis-cli", "--raw",
            data=b"SET qualification:maintained maintained-value\nLPUSH qualification:queue maintained-work\nWAITAOF 1 0 5000\n")
        if result.stdout.strip() != b"OK\n2\n1\n0":
            raise ValueError("Redis maintained writes were not fsynced on the writing connection")

    def wait_ready(self, name, component):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if component == "postgres":
                result = self.docker("exec", name, "pg_isready", "--host", "127.0.0.1",
                    "--username", "qualification", "--dbname", "qualification", check=False)
                ready = result.returncode == 0
            else:
                ready = self.redis(name, "PING", check=False).stdout.strip() == b"PONG"
            if ready:
                return
            state = json.loads(self.text("inspect", name))[0]["State"]
            if not state["Running"]:
                raise RuntimeError("Owned infrastructure process exited before readiness")
            time.sleep(.5)
        raise TimeoutError("Owned infrastructure readiness exceeded its budget")

    def boundary(self, name, component, *, legacy_root=False):
        row = json.loads(self.text("inspect", name))[0]
        host = row["HostConfig"]
        if (not host["ReadonlyRootfs"] or host["NetworkMode"] != "none" or host.get("PortBindings")
                or host["Memory"] != 1024**3 or host["MemorySwap"] != host["Memory"]
                or host["NanoCpus"] != 500_000_000 or host["PidsLimit"] != 256
                or "no-new-privileges:true" not in host["SecurityOpt"] or host["CapDrop"] != ["ALL"]
                or row["State"]["OOMKilled"] or row["RestartCount"]):
            raise ValueError("Infrastructure test did not preserve its isolation/resource contract")
        identity = process_identity(self.text("exec", name, "cat", "/proc/1/status"), legacy_root=legacy_root)
        account = "postgres" if component == "postgres" else "redis"
        expected = [int(self.text("exec", name, "id", flag, account)) for flag in ("-u", "-g")]
        if not legacy_root and [identity["uid"], identity["gid"]] != expected:
            raise ValueError("Server identity differs from its upstream service account")
        return identity

    def stop(self, name):
        self.docker("stop", "--time", "30", name)
        row = json.loads(self.text("inspect", name))[0]
        if row["State"]["OOMKilled"] or row["State"]["ExitCode"] != 0:
            raise RuntimeError("Infrastructure did not shut down cleanly")
        self.docker("rm", "--volumes", name)

    def postgres_payload(self, name, expected=POSTGRES_PAYLOAD):
        payload = json.loads(self.pg(name, "SELECT json_build_object('markers', "
            "(SELECT array_agg(id ORDER BY id) FROM qualification_marker), 'records', "
            "(SELECT json_agg(json_build_array(id,value) ORDER BY id) FROM qualification_records));").stdout)
        if payload != expected:
            raise ValueError("PostgreSQL transition changed the exact retained payload")
        return payload

    def postgres(self, upstream, maintained):
        volume = self.volume("postgres")
        binary, backup = None, None
        for index, image in enumerate((upstream, maintained, upstream)):
            name = self.start(f"pg-{index}", image, volume, "postgres", seed=index == 0)
            identity = self.boundary(name, "postgres")
            actual = self.text("exec", name, "sha256sum", "/usr/lib/postgresql/16/bin/postgres").split()[0]
            binary = actual if binary is None else binary
            if binary != actual:
                raise ValueError("PostgreSQL server binary changed across the maintenance layer")
            self.postgres_payload(name, MAINTAINED_POSTGRES_PAYLOAD if index == 2 else POSTGRES_PAYLOAD)
            version = self.pg(name, "SHOW server_version;").stdout.decode().strip()
            if version.split()[0] != SERVER_VERSIONS["postgres"]:
                raise ValueError("PostgreSQL retained state/provisioning/version did not match")
            if index == 1:
                self.pg(name, "UPDATE qualification_records SET value='maintained-three' WHERE id=3;")
                self.postgres_payload(name, MAINTAINED_POSTGRES_PAYLOAD)
                backup = self.pg(name, command=["pg_dump", "--host", "127.0.0.1", "--username", "qualification",
                    "--dbname", "qualification", "--format", "custom"]).stdout
                if not backup or len(backup) > 16 * 1024**2:
                    raise ValueError("Synthetic backup size is invalid")
            self.summary["checks"].append({"case": f"postgres-transition-{index}", "passed": True,
                "server_version": version, "server_sha256": actual, "marker_count": 1, "record_count": 3, **identity})
            self.stop(name)
        restored = self.start("pg-restored", maintained, self.volume("restored"), "postgres")
        self.pg(restored, command=["pg_restore", "--host", "127.0.0.1", "--username", "qualification",
            "--dbname", "qualification", "--no-owner", "--no-acl", "--exit-on-error"], data=backup)
        self.postgres_payload(restored, MAINTAINED_POSTGRES_PAYLOAD)
        self.summary["checks"].append({"case": "postgres-backup-restore", "passed": True,
            "restored_records": 3, **self.boundary(restored, "postgres")})
        self.stop(restored)

    def broker(self, upstream, maintained):
        self.redis_credential_controls(maintained)
        volume = self.volume("redis")
        binaries = {}
        for index, image in enumerate((upstream, maintained, maintained, upstream)):
            name = self.start(f"redis-{index}", image, volume, "redis", maintained=index in (1, 2))
            identity = self.boundary(name, "redis", legacy_root=index == 0)
            actual = self.text("exec", name, "sha256sum", "/usr/local/bin/redis-server").split()[0]
            if image in binaries and binaries[image] != actual:
                raise ValueError("Redis server bytes changed within the same immutable vendor image")
            binaries[image] = actual
            info = self.redis(name, "INFO", "server").stdout.decode()
            version = next(line.split(":", 1)[1].strip() for line in info.splitlines() if line.startswith("redis_version:"))
            if version != SERVER_VERSIONS["redis"]:
                raise ValueError("Redis server version does not match the selected release")
            if b"NOAUTH" not in self.redis(name, "PING", authenticated=False, check=False).stdout:
                raise ValueError("Unauthenticated Redis access was not denied")
            if self.redis(name, "CONFIG", "GET", "appendonly").stdout.strip() != b"appendonly\nyes":
                raise ValueError("Redis transition disabled append-only persistence")
            if index == 0:
                self.redis(name, "SET", "qualification:record", "retained-value")
                self.redis(name, "LPUSH", "qualification:queue", "durable-work")
                owners = self.text("exec", name, "sh", "-c", 'find /data -type f -exec stat -c %u {} \\;').splitlines()
                if "0" not in owners:
                    raise ValueError("Legacy Redis fixture did not create root-owned persistence files")
            expected_queue = b"maintained-work\ndurable-work" if index >= 2 else b"durable-work"
            if (self.redis(name, "GET", "qualification:record").stdout.strip() != b"retained-value"
                    or self.redis(name, "LRANGE", "qualification:queue", "0", "-1").stdout.rstrip(b"\n") != expected_queue
                    or index >= 2 and self.redis(name, "GET", "qualification:maintained").stdout.strip() != b"maintained-value"):
                raise ValueError("Redis AOF transition lost or duplicated retained work")
            if index == 1:
                self.maintained_redis_write(name)
            extra = {}
            if index in (1, 2, 3):
                if index in (1, 2) and (identity["uid"], identity["gid"]) != (999, 999):
                    raise ValueError("Official Bookworm Redis does not run as its expected account")
                if index in (1, 2) and identity["supplementary_groups"]:
                    raise ValueError("Official Redis entrypoint did not clear supplementary groups")
                owners = self.text("exec", name, "sh", "-c", 'find /data -type f -exec stat -c %u {} \\;').splitlines()
                if not owners or any(owner != str(identity["uid"]) for owner in owners):
                    raise ValueError("Maintained Redis did not adopt existing persistence-file ownership")
                argv = self.docker("exec", name, "cat", "/proc/1/cmdline").stdout
                if self.environment["REDIS_PASSWORD"].encode() in argv:
                    raise ValueError("Maintained Redis exposes its password in process arguments")
                config = self.redis(name, "INFO", "server").stdout.decode()
                path = next(line.split(":", 1)[1].strip() for line in config.splitlines() if line.startswith("config_file:"))
                if not path.startswith("/tmp/") or ".." in path:
                    raise ValueError("Redis secret configuration is outside its private tmpfs")
                mode = self.text("exec", name, "stat", "-c", "%a:%u:%g", path)
                if mode != f"600:{identity['uid']}:{identity['gid']}":
                    raise ValueError("Redis secret configuration has unexpected access")
                extra = {"password_not_in_argv": True, "private_config_mode": "0600", "special_character_auth": True}
            self.summary["checks"].append({"case": f"redis-transition-{index}", "passed": True,
                "server_sha256": actual, "server_version": version, "record_present": True,
                "distribution": "bookworm" if index in (1, 2) else "alpine",
                "durable_queue_length": 2 if index else 1, "appendonly": True,
                "maintained_write_verified": index >= 2, "exact_payload_verified": True, **identity, **extra})
            self.stop(name)

    def redis_credential_controls(self, image):
        """Reject absent credentials before starting a server or creating state."""
        image_id = self.summary["images"][image]["image_id"]
        controls = []
        for case in ("unset", "empty"):
            name = f"tl-infrastructure-{self.run_id}-redis-password-{case}"
            arguments = ["run", "--rm", "--name", name, "--label", self.label,
                "--platform", self.platform, "--network", "none", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges:true", "--cpus", ".5", "--memory", "128m",
                "--pids-limit", "64", "--tmpfs", "/tmp:rw,noexec,nosuid,size=1m,mode=1777",
                "--tmpfs", "/data:rw,noexec,nosuid,size=1m,mode=0700"]
            if case == "empty":
                arguments += ["--env", "REDIS_PASSWORD="]
            result = self.docker(*arguments, image_id, *redis_command(), check=False)
            if result.returncode != 1 or result.stdout or result.stderr.strip() != b"Redis password must be configured.":
                raise ValueError("Redis accepted missing credentials or emitted unexpected diagnostics")
            controls.append({"case": case, "rejected_before_startup": True, "diagnostic_contains_secret": False})
        self.summary["redis_credential_controls"] = controls

    def close(self):
        failures = []
        for kind, listing, removal in (("container", ("ps", "--all", "--quiet"), ("rm", "--force", "--volumes")),
                ("volume", ("volume", "ls", "--quiet"), ("volume", "rm"))):
            remaining = None
            for sweep in range(2):
                try:
                    identities = self.text(*listing, "--filter", f"label={self.label}").splitlines()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    failures.append(f"{kind}-discovery")
                    continue
                for identity in identities:
                    try:
                        self.docker(*removal, identity)
                    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                        failures.append(f"{kind}-removal")
                try:
                    remaining = self.text(*listing, "--filter", f"label={self.label}").splitlines()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    remaining = None
                    failures.append(f"{kind}-verification")
                if remaining == []:
                    if sweep == 0 and self.summary["status"] == "failed":
                        # Cover a daemon-accepted create whose client reply was
                        # lost. A failure remains failed even after cleanup.
                        time.sleep(2)
                    else:
                        break
            if remaining is None or remaining:
                failures.append(f"{kind}-cleanup-unverified")
        self.summary["cleanup"] = {"status": "failed" if failures else "passed", "errors": failures,
            "ownership_label": self.label}
        return not failures


def main():
    def interrupted(*_args):
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, interrupted)
    parser = argparse.ArgumentParser(description=__doc__)
    for component in ("postgres", "redis"):
        parser.add_argument(f"--{component}-image", required=True)
        parser.add_argument(f"--upstream-{component}-image", required=True)
    parser.add_argument("--platform", choices=("linux/amd64", "linux/arm64"), required=True)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--expected-revision")
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.expected_version):
        parser.error("Expected version must be X.Y.Z")
    if args.expected_revision and not re.fullmatch(r"[a-f0-9]{40}", args.expected_revision):
        parser.error("Expected revision must be a full Git SHA")
    images = {"postgres": (image_reference(args.upstream_postgres_image, "postgres", upstream=True),
                           image_reference(args.postgres_image, "postgres", upstream=False)),
              "redis": (previous_redis_reference(args.upstream_redis_image),
                        vendor_redis_reference(args.redis_image, args.platform))}
    with tempfile.TemporaryDirectory(prefix="threatlens-infrastructure-") as temporary:
        qualification = Qualification(Path(temporary), platform=args.platform, app_version=args.expected_version,
            revision=args.expected_revision)
        try:
            for component, (upstream, maintained) in images.items():
                before = qualification.observe_image(upstream, maintained=False)
                after = qualification.observe_image(maintained, maintained=True, vendor_redis=component == "redis")
                for key in ("Entrypoint", "Cmd", "User", "WorkingDir", "Volumes", "ExposedPorts", "StopSignal"):
                    if before.get(key) != after.get(key):
                        raise ValueError("Maintained image changed an upstream startup/storage contract")
                if component == "postgres":
                    qualification.postgres(upstream, maintained)
                else:
                    qualification.broker(upstream, maintained)
            qualification.summary["status"] = "passed"
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, StopIteration) as error:
            qualification.summary["failure_type"] = type(error).__name__
        finally:
            if not qualification.close():
                qualification.summary["status"] = "failed"
            args.evidence_dir.mkdir(parents=True, exist_ok=True)
            (args.evidence_dir / "infrastructure-summary.json").write_text(json.dumps(qualification.summary, indent=2) + "\n")
        print(f"Infrastructure image qualification: {qualification.summary['status']}; "
            f"{len(qualification.summary['checks'])} checks; cleanup {qualification.summary['cleanup']['status']}")
        return 0 if qualification.summary["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
