from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import collect_local_image_inventory as local
from security_image_fixtures import digest, records


class ScannerModel:
    def __init__(self):
        self.commands = []
        self.fail_component = self.cross_component = self.mismatched_id = None
        self.inspected = {}

    def run(self, command, **kwargs):
        self.commands.append(command)
        if command[1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "Version: 0.76.2\n", "")
        if command[:3] == ["docker", "image", "inspect"]:
            image = command[-1]
            component = image.split("threatlens-", 1)[1].split(":", 1)[0]
            identity = digest(component)
            self.inspected[identity] = component
            return subprocess.CompletedProcess(command, 0, json.dumps([{"Id": identity, "Os": "linux", "Architecture": "amd64"}]), "")
        identity = image = command[-1]
        assert identity in self.inspected, "Scanner must use observed IDs, never mutable tags"
        component = self.inspected[identity]
        if component == self.fail_component:
            return subprocess.CompletedProcess(command, 2, "synthetic-private-diagnostic", "")
        self.assertions(command, kwargs)
        scan, sbom = records(component, "linux/amd64", image, identity)
        if component == self.mismatched_id:
            scan["Metadata"]["ImageID"] = digest("changed-after-inspection")
        if component == self.cross_component:
            scan["Metadata"]["ImageConfig"]["config"]["Labels"]["io.threatlens.component"] = "web"
        destination = Path(command[command.index("--output") + 1])
        destination.write_text(json.dumps(scan if command[command.index("--format") + 1] == "json" else sbom))
        return subprocess.CompletedProcess(command, 0, "", "")

    @staticmethod
    def assertions(command, kwargs):
        assert "--ignore-unfixed=false" in command
        assert command[command.index("--config") + 1].endswith("trivy-empty.yaml")
        assert not any(key.startswith("TRIVY_") for key in kwargs["env"])


class LocalInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.policy = self.root / "policy.json"
        self.policy.write_text(json.dumps({"schema_version": 1, "exceptions": []}))
        self.scanner = ScannerModel()

    def tearDown(self):
        self.temporary.cleanup()

    def collect(self):
        return local.collect(tag="review", platform="linux/amd64", output=self.root / "output",
                             policy=self.policy, runner=self.scanner.run)

    def test_all_four_actual_local_identities_receive_complete_evidence(self):
        result = self.collect()
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["components"]), 4)
        for component in local.COMPONENTS:
            self.assertTrue((self.root / "output" / component / "inventory.json").exists())

    def test_failed_component_retains_failure_and_does_not_skip_other_images(self):
        self.scanner.fail_component = "redis"
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertEqual(len(result["components"]), 4)
        self.assertFalse(result["components"][-1]["passed"])
        self.assertNotIn("synthetic-private-diagnostic", (self.root / "output/qualification.json").read_text())

    def test_first_party_component_mismatch_is_not_clean(self):
        self.scanner.cross_component = "postgres"
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertTrue((self.root / "output/postgres/scan.json").exists())
        self.assertFalse((self.root / "output/postgres/inventory.json").exists())

    def test_existing_evidence_is_never_reused_as_a_fresh_pass(self):
        self.assertTrue(self.collect()["passed"])
        self.assertFalse(self.collect()["passed"])

    def test_scanner_uses_observed_ids_and_a_retagged_identity_cannot_pass(self):
        self.scanner.mismatched_id = "postgres"
        result = self.collect()
        self.assertFalse(result["passed"])
        scans = [command for command in self.scanner.commands if "--format" in command]
        self.assertTrue(all(command[-1].startswith("sha256:") for command in scans))
        self.assertFalse(next(row for row in result["components"] if row["component"] == "postgres")["passed"])


if __name__ == "__main__":
    unittest.main()
