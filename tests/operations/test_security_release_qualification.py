"""Synthetic qualification evidence; never a real release approval."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import release_qualification as qualification
from security import promote_images
from security_image_fixtures import COMMIT, VERSION, digest, write_set
from test_security_promotion import RegistryModel


class ReleaseQualificationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        digests, self.evidence, self.policy, self.sources = write_set(self.root)
        registry = RegistryModel(self.sources, existing=False)
        args = {"digests": digests, "evidence": self.evidence, "policy": self.policy,
                "output": self.root / "promoted", "commit": COMMIT, "version": VERSION,
                "ref_type": "tag", "ref_name": "v" + VERSION, "registry": registry, "runner": registry.run,
                "recovery_artifact_id": "123", "runtime_config": self.root / "runtime-images.json"}
        self.assertTrue(promote_images.promote(**args, prepare_only=True)["passed"])
        self.promoted = promote_images.promote(**args, plan=self.root / "promoted/recovery-plan.json")
        self.assertTrue(self.promoted["passed"])
        self.cohort = json.loads((self.root / "promoted/release-set.json").read_text())
        self.components = self.cohort["components"]
        self.chosen = {"reuse": True, "components": deepcopy(self.components)}
        self.selection = self.write("selection.json", self.chosen)
        self.common = {"selection": self.selection, "component": "backend", "version": VERSION,
                       "commit": COMMIT, "ref_type": "tag", "ref_name": "v" + VERSION}
        self.selector = patch.object(qualification, "select_platform", side_effect=lambda _, **args:
                                     self.sources[args["component"]][args["platform"]])
        self.selector.start()
        self.addCleanup(self.selector.stop)
        config = patch.object(qualification, "CONFIG", self.root / "runtime-images.json")
        config.start()
        self.addCleanup(config.stop)

    def write(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value))
        return path

    def leaf(self, **changes):
        folder = self.evidence / "image-security-backend-linux-amd64"
        args = {**self.common, "platform": "linux/amd64", "digest": self.sources["backend"]["linux/amd64"],
                "inventory": folder / "inventory.json", "scan": folder / "scan.json",
                "sbom": folder / "sbom.spdx.json", "policy": self.policy}
        return qualification.predicate(**{**args, **changes})

    def index(self, **changes):
        cohort = self.write("release-set.json", self.cohort)
        promotion = self.write("promotion.json", self.promoted)
        args = {**self.common, "platform": "index", "digest": self.components["backend"]["index_digest"],
                "release_set": cohort, "promotion": promotion}
        return qualification.predicate(**{**args, **changes})

    def test_platform_claim_binds_fresh_exact_evidence_without_claiming_rebuild(self):
        result = self.leaf()
        self.assertFalse(result["build_performed_in_this_run"])
        self.assertEqual(result["operation"], "release-qualification")
        self.assertEqual(result["qualification"]["blocking_findings"], 0)
        self.assertEqual(result["selection_sha256"], qualification.sha256(self.selection))
        self.assertEqual(set(result["qualification"]["inputs_sha256"]), {"scan", "sbom", "policy"})

    def test_different_subject_or_modified_inventory_cannot_be_attested(self):
        with self.assertRaises(ValueError):
            self.leaf(digest=digest("another subject"))
        folder = self.evidence / "image-security-backend-linux-amd64"
        record = json.loads((folder / "inventory.json").read_text())
        record["sbom"]["package_count"] += 1
        (folder / "inventory.json").write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            self.leaf()

    def test_new_blocking_scan_cannot_reuse_an_old_success_record(self):
        path = self.evidence / "image-security-backend-linux-amd64/scan.json"
        scan = json.loads(path.read_text())
        scan["Results"] = [{"Target": "synthetic", "Vulnerabilities": [{"VulnerabilityID": "CVE-synthetic",
            "PkgName": "synthetic", "InstalledVersion": "1", "FixedVersion": "2", "Severity": "CRITICAL"}]}]
        path.write_text(json.dumps(scan))
        with self.assertRaises(ValueError):
            self.leaf()

    def test_fresh_build_or_incomplete_security_inputs_are_not_reuse_qualification(self):
        self.write("selection.json", {**self.chosen, "reuse": False})
        with self.assertRaises(ValueError):
            self.leaf()
        self.write("selection.json", self.chosen)
        with self.assertRaises(ValueError):
            self.leaf(scan=None)

    def test_index_claim_requires_the_whole_completed_matching_cohort(self):
        result = self.index()
        self.assertFalse(result["build_performed_in_this_run"])
        self.assertEqual(result["qualification"]["kind"], "completed-release-promotion")
        with self.assertRaises(ValueError):
            self.index(digest=digest("another index"))
        self.components["web"]["platforms"]["linux/arm64"] = digest("changed web leaf")
        with self.assertRaises(ValueError):
            self.index()

    def test_failed_or_partial_promotion_is_not_completed_qualification(self):
        path = self.write("failed.json", {**self.promoted, "passed": False})
        with self.assertRaises(ValueError):
            self.index(promotion=path)
        self.components.pop("web")
        with self.assertRaises(ValueError):
            self.index()

    def test_completed_claim_requires_recovery_ack_hash_journal_and_vendor_binding(self):
        bad = deepcopy(self.promoted)
        cases = []
        for field in ("schema_version", "recovery_artifact_id", "recovery_plan_sha256", "checkpoints"):
            value = deepcopy(bad)
            value.pop(field)
            cases.append(value)
        cases.extend([{**bad, "journal_failed": True}, {**bad, "manual_recovery_required": True},
                      {**bad, "recovery_artifact_id": "0"}, {**bad, "checkpoints": bad["checkpoints"][:-1]}])
        vendor = deepcopy(bad)
        vendor["recovery_plan"]["external_dependencies"]["redis"]["index_digest"] = digest("changed vendor")
        cases.append(vendor)
        for number, value in enumerate(cases):
            with self.subTest(case=number), self.assertRaises(ValueError):
                self.index(promotion=self.write("bad.json", value))


if __name__ == "__main__":
    unittest.main()
