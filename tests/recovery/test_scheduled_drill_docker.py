"""Opt-in local test of the scheduler against a new internal-only Compose project."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "tests" / "recovery" / "docker-compose.e2e.yml"


@unittest.skipUnless(
    os.environ.get("THREATLENS_RUN_SCHEDULED_DRILL_E2E") == "1",
    "set THREATLENS_RUN_SCHEDULED_DRILL_E2E=1 to test with disposable containers",
)
class ScheduledDrillDockerTests(unittest.TestCase):
    def setUp(self) -> None:
        backend = os.environ.get("RECOVERY_E2E_BACKEND_IMAGE", "")
        self.assertRegex(backend, r"^sha256:[0-9a-f]{64}$", "An immutable local backend image ID is required")
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = f"threatlens-drill-e2e-{secrets.token_hex(8)}"
        self.env = {"PATH": os.defpath, "DOCKER_HOST": "unix:///var/run/docker.sock"}
        self.env_file = self.root / "recovery.env"
        values = {f"RECOVERY_E2E_{name}": secrets.token_hex(24) for name in (
            "ADMIN_PASSWORD", "ENCRYPTION_KEY", "JWT_SECRET", "POSTGRES_PASSWORD",
            "RUNTIME_PASSWORD", "MIGRATION_PASSWORD", "REDIS_PASSWORD",
        )}
        values["RECOVERY_E2E_BACKEND_IMAGE"] = backend
        self.env_file.write_text("".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")
        self.env_file.chmod(0o600)
        self.addCleanup(self._compose, "down", "--volumes")

    def _compose(self, *command: str) -> str:
        result = subprocess.run(
            ["docker", "compose", "--env-file", str(self.env_file), "--file", str(COMPOSE),
             "--project-name", self.project, *command],
            env=self.env, text=True, capture_output=True, check=False, timeout=300,
        )
        self.assertEqual(result.returncode, 0, f"Disposable Compose {command[0]} failed for {self.project}")
        return result.stdout.strip()

    def _query(self, query: str) -> str:
        return self._compose(
            "exec", "-T", "db", "psql", "-XAt", "--set=ON_ERROR_STOP=1",
            "--username", "postgres", "--dbname", "threatlens", "--command", query,
        )

    def test_fresh_backup_drill_leaves_original_database_intact(self) -> None:
        self._compose("up", "--detach", "--wait", "--pull", "never", "db", "redis")
        self._compose("run", "--rm", "--no-deps", "--pull", "never", "migrate")
        self._compose("run", "--rm", "--no-deps", "--pull", "never", "api", "python", "-m", "app.scripts.seed_admin")
        query = ("SELECT oid, (SELECT count(*) FROM users), (SELECT version_num FROM alembic_version) "
                 "FROM pg_database WHERE datname=current_database()")
        source = self._query(query)
        self.assertIn("|1|", source)
        journal, backups = self.root / "journal", self.root / "backups"
        for directory in (journal, backups):
            directory.mkdir(mode=0o700)
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "scripts/recovery/scheduled_drill.py"),
             "--compose-file", str(COMPOSE), "--env-file", str(self.env_file),
             "--project-name", self.project, "--journal-dir", str(journal),
             "--output-dir", str(backups), "--timeout-seconds", "300"],
            env=self.env, capture_output=True, text=True, check=False, timeout=390,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state = json.loads((journal / "scheduled-drill.json").read_text())
        self.assertEqual(state["status"], "passed")
        self.assertGreater(state["table_count"], 0)
        self.assertEqual(state["alembic_revision"], source.split("|")[-1])
        [archive] = backups.glob("*/database.dump")
        self.assertEqual(state["archive_sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(self._query(query), source)
        self.assertEqual(self._query(
            "SELECT count(*) FROM system_operation_runs WHERE status='succeeded' "
            "AND operation_type IN ('backup','restore_drill')"
        ), "2")


if __name__ == "__main__":
    unittest.main()
