from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import export_infrastructure_materials as materials

REVISION = "a" * 40
IDENTITY = "sha256:" + "b" * 64


class DockerModel:
    def __init__(self):
        self.commands = []
        self.created = False
        self.owner = self.fail_at = None
        self.wrong_identity = False

    def run(self, command, **kwargs):
        self.commands.append(command)
        args = command[1:]
        if self.fail_at == args[0]:
            return subprocess.CompletedProcess(command, 1, "synthetic-private-output", "")
        if args[:2] == ["image", "inspect"]:
            data = [{"Id": IDENTITY, "Os": "linux", "Architecture": "amd64", "Config": {"Labels": {
                "org.opencontainers.image.title": "ThreatLens PostgreSQL", "io.threatlens.component": "postgres",
                "org.opencontainers.image.version": "2.3.0", "org.opencontainers.image.revision": REVISION,
                "io.threatlens.source-materials": "https://example.test/postgres-source.tar.gz"}}}]
            stdout = json.dumps(data)
        elif args[0] == "create":
            assert args[-1] == IDENTITY, "Create must use the observed ID, never a tag"
            self.created = True
            self.owner = args[args.index("--label") + 1].split("=", 1)[1]
            stdout = "c" * 64
        elif args[:2] == ["container", "inspect"]:
            stdout = json.dumps([{"Image": "wrong" if self.wrong_identity else IDENTITY,
                "Config": {"Labels": {"io.threatlens.material-export": self.owner}}}])
        elif args[0] == "cp":
            (Path(args[-1]) / "metadata.json").write_text(json.dumps({"vcs_ref": REVISION}))
            stdout = ""
        elif args[0] == "ps":
            stdout = ("c" * (64 if "--no-trunc" in args else 12)) if self.created else ""
        elif args[0] == "rm":
            self.created = False
            stdout = ""
        else:
            raise AssertionError(command)
        return subprocess.CompletedProcess(command, 0, stdout, "")


class MaterialExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.output = Path(self.temporary.name) / "export"
        self.docker = DockerModel()
        self.source = Path(self.temporary.name) / "source"
        self.source.mkdir()
        (self.source / "postgres-source-coverage.json").write_text(json.dumps({
            "source_asset_url": "https://example.test/postgres-source.tar.gz"}))

    def tearDown(self):
        self.temporary.cleanup()

    def export(self):
        return materials.export(image="threatlens-postgres:review", component="postgres", platform="linux/amd64",
            version="2.3.0", revision=REVISION, output=self.output, runner=self.docker.run, source=self.source,
            verifier=lambda *args, **kwargs: {"verified_files": 1})

    def test_observed_image_id_is_exported_without_running_a_server_and_owned_volume_is_removed(self):
        result = self.export()
        self.assertTrue(result["passed"])
        self.assertTrue(result["cleanup_verified"])
        self.assertFalse(any(command[1] == "run" for command in self.docker.commands))
        self.assertTrue(all("--no-trunc" in command for command in self.docker.commands if command[1] == "ps"))
        self.assertFalse(self.docker.created)

    def test_copy_failure_withholds_responses_and_cleans_the_owned_container(self):
        self.docker.fail_at = "cp"
        result = self.export()
        self.assertFalse(result["passed"])
        self.assertTrue(result["cleanup_verified"])
        self.assertFalse(self.docker.created)
        self.assertNotIn("synthetic-private-output", json.dumps(result))

    def test_container_identity_drift_cannot_export_other_image_materials(self):
        self.docker.wrong_identity = True
        result = self.export()
        self.assertFalse(result["passed"])
        self.assertFalse(any(command[1] == "cp" for command in self.docker.commands))
        self.assertFalse(self.docker.created)

    def test_cleanup_failure_cannot_report_success(self):
        self.docker.fail_at = "rm"
        result = self.export()
        self.assertFalse(result["passed"])
        self.assertFalse(result["cleanup_verified"])

    def test_upstream_redis_cannot_be_exported_as_owned_postgres_materials(self):
        with self.assertRaises(ValueError):
            materials.export(image="docker.io/library/redis@" + IDENTITY, component="redis", platform="linux/amd64",
                version="2.3.0", revision=REVISION, output=self.output, runner=self.docker.run)
        self.assertEqual(self.docker.commands, [])


if __name__ == "__main__":
    unittest.main()
