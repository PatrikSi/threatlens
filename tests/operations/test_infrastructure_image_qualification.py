"""Bounded qualification guards and teardown; no Docker daemon is used."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("infrastructure_qualification", ROOT / "scripts/verify_infrastructure_images.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def status(uid="999", gid="999", caps="0000000000000000", privileges="1"):
    return f"Uid:\t{uid} {uid} {uid} {uid}\nGid:\t{gid} {gid} {gid} {gid}\nCapEff:\t{caps}\nNoNewPrivs:\t{privileges}\n"


class InfrastructureQualificationTests(unittest.TestCase):
    def test_selected_server_versions_follow_the_reviewed_source_lock(self):
        lock = json.loads((ROOT / "docker/infrastructure/sources.lock.json").read_text())
        self.assertEqual(module.SERVER_VERSIONS, {name: row["server_version"] for name, row in lock["components"].items()})

    def test_container_start_uses_observed_image_bytes_after_tag_changes(self):
        qualification = self.fixture()
        digest = "sha256:" + "b" * 64
        qualification.summary["images"] = {"threatlens-redis:owned": {"image_id": digest}}
        qualification.run_id, qualification.platform = "owned", "linux/amd64"
        qualification.docker = Mock()
        qualification.text = Mock(return_value=json.dumps([{"Image": digest}]))
        qualification.wait_ready = Mock()
        qualification.start("redis-1", "threatlens-redis:owned", "owned", "redis", maintained=True)
        args = qualification.docker.call_args.args
        self.assertEqual(args[-2:], (digest, "threatlens-start-redis"))
        self.assertNotIn("threatlens-redis:owned", args)
        qualification.text.return_value = json.dumps([{"Image": "sha256:" + "c" * 64}])
        with self.assertRaises(ValueError):
            qualification.start("redis-2", "threatlens-redis:owned", "owned", "redis", maintained=True)

    def test_same_row_counts_with_corrupted_payload_cannot_pass(self):
        qualification = self.fixture()
        changed = {"markers": [1], "records": [[1, "changed"], [2, "retained-two"], [3, "retained-three"]]}
        qualification.pg = Mock(return_value=subprocess.CompletedProcess([], 0, stdout=json.dumps(changed).encode()))
        with self.assertRaises(ValueError):
            qualification.postgres_payload("owned")

    def test_persistence_fence_shares_the_writing_connection_and_requires_all_replies(self):
        qualification = self.fixture()
        qualification.docker = Mock(return_value=subprocess.CompletedProcess([], 0, stdout=b"OK\n2\n1\n0\n"))
        qualification.maintained_redis_write("owned")
        qualification.docker.assert_called_once()
        call = qualification.docker.call_args
        self.assertIn("--interactive", call.args)
        commands = call.kwargs["data"].decode().splitlines()
        self.assertEqual([line.split()[0] for line in commands], ["SET", "LPUSH", "WAITAOF"])
        for reply in (b"OK\n2\n0\n0", b"1\n0", b"OK\n1\n1\n0", b"ERR\n2\n1\n0"):
            qualification.docker.return_value.stdout = reply
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                qualification.maintained_redis_write("owned")

    def test_upstream_and_maintained_subjects_cannot_be_substituted(self):
        digest = "a" * 64
        self.assertEqual(module.image_reference(f"docker.io/library/postgres@sha256:{digest}", "postgres", upstream=True),
                         f"docker.io/library/postgres@sha256:{digest}")
        self.assertEqual(module.image_reference("threatlens-redis:owned", "redis", upstream=False), "threatlens-redis:owned")
        for value in ("--privileged", "redis:7.4.12-alpine", "evil.example/postgres:16.16", "postgres:16.16; touch /tmp/unowned"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                module.image_reference(value, "postgres", upstream=False)

    def test_server_identity_requires_no_root_group_or_capabilities(self):
        self.assertEqual(module.process_identity(status())["uid"], 999)
        for raw in (status(uid="0"), status(gid="0"), status(caps="0000000000000001"),
                    status(privileges="0"), status().replace("999 999 999 999", "999 0 999 999", 1), ""):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                module.process_identity(raw)

    def test_old_root_fixture_is_explicit_and_never_accepted_as_maintained_identity(self):
        raw = status(uid="0", gid="0", caps="00000000000000cb")
        with self.assertRaises(ValueError):
            module.process_identity(raw)
        self.assertTrue(module.process_identity(raw, legacy_root=True)["legacy_root_fixture"])
        with self.assertRaises(ValueError):
            module.process_identity(status(uid="0", gid="0", caps="00000000002000cb"), legacy_root=True)

    def fixture(self):
        qualification = object.__new__(module.Qualification)
        qualification.label = "threatlens.infrastructure.run=" + "a" * 32
        qualification.summary = {"status": "passed"}
        return qualification

    def test_cleanup_removes_all_exact_owned_resources_and_verifies_absence(self):
        qualification = self.fixture()
        qualification.text = Mock(side_effect=["container-one\ncontainer-two", "", "volume-one", ""])
        qualification.docker = Mock()
        self.assertTrue(qualification.close())
        self.assertEqual(qualification.docker.call_count, 3)
        for call in qualification.text.call_args_list:
            self.assertIn(f"label={qualification.label}", call.args)
        self.assertEqual(qualification.summary["cleanup"]["status"], "passed")

    def test_removal_failure_still_attempts_other_resources_and_cannot_pass(self):
        qualification = self.fixture()
        qualification.text = Mock(side_effect=["one\ntwo", "", "volume", ""])
        qualification.docker = Mock(side_effect=[RuntimeError("fixture removal failed"), None, None])
        self.assertFalse(qualification.close())
        self.assertEqual(qualification.docker.call_count, 3)
        self.assertIn("container-removal", qualification.summary["cleanup"]["errors"])

    def test_unavailable_inventory_remains_unknown_and_still_attempts_volume_cleanup(self):
        qualification = self.fixture()
        qualification.text = Mock(side_effect=[RuntimeError("offline"), RuntimeError("offline"), "volume", ""])
        qualification.docker = Mock()
        self.assertFalse(qualification.close())
        qualification.docker.assert_called_once_with("volume", "rm", "volume")
        self.assertIn("container-cleanup-unverified", qualification.summary["cleanup"]["errors"])

    def test_docker_failure_never_exports_arguments_stdout_or_credentials(self):
        qualification = self.fixture()
        qualification.environment = {}
        secret = "inactive-fixture-value"
        with patch.object(module.subprocess, "run", return_value=subprocess.CompletedProcess([], 1,
                stdout=secret.encode(), stderr=secret.encode())), self.assertRaisesRegex(RuntimeError, "operation exec failed") as caught:
            qualification.docker("exec", "owned", "redis-cli", secret)
        self.assertNotIn(secret, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
