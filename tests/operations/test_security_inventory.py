from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import image_inventory as images
from security import secret_scan as secrets

IMAGE = "ghcr.io/patriksi/threatlens-backend@sha256:" + "a" * 64
TODAY = date(2026, 12, 20)


class ImageInventoryTests(unittest.TestCase):
    def setUp(self):
        self.scan = {"ArtifactName": IMAGE, "ArtifactType": "container_image",
                     "Metadata": {"RepoDigests": [IMAGE], "ImageConfig": {"os": "linux", "architecture": "amd64",
                         "config": {"Labels": {"org.opencontainers.image.title": "ThreatLens Backend"}}}}, "Results": [{
            "Target": "synthetic", "Vulnerabilities": [{
                "VulnerabilityID": "CVE-2026-0001", "PkgName": "synthetic-package",
                "InstalledVersion": "1.0", "FixedVersion": "1.1", "Severity": "HIGH",
            }],
        }]}
        self.purl = "pkg:oci/threatlens-backend@sha256:" + "a" * 64 + "?arch=amd64&repository_url=ghcr.io%2Fpatriksi%2Fthreatlens-backend"
        self.sbom = {"spdxVersion": "SPDX-2.3", "name": IMAGE, "packages": [
            {"name": "synthetic-package"}, {"name": IMAGE, "externalRefs": [
                {"referenceType": "purl", "referenceLocator": self.purl},
            ]},
        ]}
        self.policy = {"schema_version": 1, "exceptions": []}

    def inventory(self):
        return images.inventory(self.scan, self.sbom, self.policy, image=IMAGE,
                                platform="linux/amd64", today=TODAY)

    def exception(self, **changes):
        entry = {
            "image_component": "backend", "target": "synthetic",
            "id": "CVE-2026-0001", "package": "synthetic-package", "installed_version": "1.0",
            "owner": "maintainer", "reviewer": "independent-reviewer", "reason": "synthetic explanation",
            "evidence": "https://example.test/advisory", "reviewed": "2026-12-19", "expires": "2027-01-19",
            "disposition": "not_affected", "platforms": ["linux/amd64"],
        }
        self.policy["exceptions"] = [{**entry, **changes}]

    def test_fixable_high_blocks_and_lower_unfixed_is_retained(self):
        low = deepcopy(self.scan["Results"][0]["Vulnerabilities"][0])
        low.update(VulnerabilityID="CVE-2026-0002", Severity="LOW", FixedVersion="")
        self.scan["Results"][0]["Vulnerabilities"].append(low)
        result = self.inventory()
        self.assertEqual(result["blocking_findings"], 1)
        self.assertEqual(result["unreviewed_findings"], 2)
        self.assertEqual(result["counts"], {"HIGH": 1, "LOW": 1})

    def test_accepted_risk_does_not_override_high_gate(self):
        self.exception(disposition="accepted_risk")
        self.assertEqual(self.inventory()["blocking_findings"], 1)

    def test_explicit_not_affected_disposition_is_attached(self):
        self.exception()
        result = self.inventory()
        self.assertEqual(result["blocking_findings"], 0)
        self.assertEqual(result["unreviewed_findings"], 0)
        self.assertEqual(result["findings"][0]["disposition"]["reviewer"], "independent-reviewer")

    def test_wrong_version_or_platform_cannot_borrow_exception(self):
        self.exception(installed_version="0.9")
        self.assertEqual(self.inventory()["blocking_findings"], 1)
        self.exception(platforms=["linux/arm64"])
        self.assertEqual(self.inventory()["blocking_findings"], 1)

    def test_expired_future_or_unbounded_exceptions_are_rejected(self):
        for changes in ({"expires": "2026-12-19"}, {"reviewed": "2026-12-21"},
                        {"expires": "2027-12-20"}, {"owner": " "}, {"reviewer": ""}):
            with self.subTest(changes=changes):
                self.exception(**changes)
                with self.assertRaises(ValueError):
                    self.inventory()

    def test_wrong_subject_missing_results_or_empty_sbom_are_not_clean(self):
        for change in ("subject", "results", "sbom"):
            with self.subTest(change=change):
                original = deepcopy(self.scan), deepcopy(self.sbom)
                if change == "subject":
                    self.scan["ArtifactName"] = IMAGE + "-wrong"
                elif change == "results":
                    self.scan.pop("Results")
                else:
                    self.sbom["packages"] = []
                with self.assertRaises(ValueError):
                    self.inventory()
                self.scan, self.sbom = original

    def test_duplicate_exceptions_and_unknown_severity_are_rejected(self):
        self.exception()
        self.policy["exceptions"].append(deepcopy(self.policy["exceptions"][0]))
        with self.assertRaises(ValueError):
            self.inventory()
        self.policy["exceptions"] = []
        self.scan["Results"][0]["Vulnerabilities"][0]["Severity"] = "invented"
        with self.assertRaises(ValueError):
            self.inventory()

    def test_cyclonedx_and_empty_scan_are_supported(self):
        self.sbom = {"bomFormat": "CycloneDX", "specVersion": "1.6", "components": [{"name": "fixture"}],
                     "metadata": {"component": {"name": IMAGE, "purl": self.purl}}}
        self.scan["Results"] = []
        result = self.inventory()
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["sbom"]["format"], "CycloneDX-1.6")

    def test_sbom_from_another_image_cannot_be_attached_to_the_scan(self):
        self.sbom["name"] = "ghcr.io/patriksi/threatlens-web@sha256:" + "b" * 64
        with self.assertRaisesRegex(ValueError, "SPDX subject"):
            self.inventory()

    def test_backend_disposition_cannot_waive_web_vulnerability(self):
        self.exception(disposition="not_affected")
        web = IMAGE.replace("threatlens-backend", "threatlens-web")
        self.scan["ArtifactName"] = web
        self.scan["Metadata"]["RepoDigests"] = [web]
        self.scan["Metadata"]["ImageConfig"]["config"]["Labels"]["org.opencontainers.image.title"] = "ThreatLens Web"
        self.sbom["name"] = web
        self.sbom["packages"][-1]["name"] = web
        self.sbom["packages"][-1]["externalRefs"][0]["referenceLocator"] = self.purl.replace("threatlens-backend", "threatlens-web")
        result = images.inventory(self.scan, self.sbom, self.policy, image=web,
                                  platform="linux/amd64", today=TODAY)
        self.assertEqual(result["blocking_findings"], 1)
        self.assertEqual(result["unreviewed_findings"], 1)

    def test_disposition_cannot_cross_package_target(self):
        self.exception(disposition="false_positive", target="another-environment")
        self.assertEqual(self.inventory()["blocking_findings"], 1)
        self.assertEqual(self.inventory()["unreviewed_findings"], 1)

    def test_platform_mismatch_and_missing_metadata_are_not_clean(self):
        for metadata in (None, {}, {"ImageConfig": {"os": "linux", "architecture": "arm64"}}):
            with self.subTest(metadata=metadata):
                self.scan["Metadata"] = metadata
                with self.assertRaisesRegex(ValueError, "requested platform"):
                    self.inventory()

    def test_native_image_qualification_binds_docker_id_platform_and_spdx_root(self):
        image, identity = "threatlens-backend:review", "sha256:" + "c" * 64
        self.scan["ArtifactName"] = self.sbom["name"] = image
        self.scan["Metadata"]["ImageID"] = identity
        self.scan["Metadata"]["ImageConfig"]["config"] = {
            "Labels": {"org.opencontainers.image.title": "ThreatLens Backend"},
        }
        self.sbom["packages"].append({"name": image, "externalRefs": [{
            "referenceType": "purl", "referenceLocator": f"pkg:oci/threatlens-backend@{identity}?arch=amd64",
        }]})
        result = images.inventory(self.scan, self.sbom, self.policy, image=image,
                                  platform="linux/amd64", today=TODAY, local_image_id=identity)
        self.assertEqual(result["subject"]["kind"], "docker_image_id")
        self.assertEqual(result["subject"]["image_id"], identity)
        self.assertNotIn("digest", result["subject"])
        for wrong in ("docker_id", "sbom_id", "sbom_arch"):
            with self.subTest(wrong=wrong):
                scan, sbom = deepcopy(self.scan), deepcopy(self.sbom)
                if wrong == "docker_id":
                    scan["Metadata"]["ImageID"] = "sha256:" + "d" * 64
                else:
                    ref = sbom["packages"][-1]["externalRefs"][0]
                    ref["referenceLocator"] = ref["referenceLocator"].replace(
                        identity if wrong == "sbom_id" else "arch=amd64",
                        "sha256:" + "d" * 64 if wrong == "sbom_id" else "arch=arm64",
                    )
                with self.assertRaises(ValueError):
                    images.inventory(scan, sbom, self.policy, image=image,
                                     platform="linux/amd64", today=TODAY, local_image_id=identity)

    def test_native_mode_cannot_relabel_registry_subjects(self):
        with self.assertRaisesRegex(ValueError, "Local qualification"):
            images.inventory(self.scan, self.sbom, self.policy, image=IMAGE,
                             platform="linux/amd64", today=TODAY, local_image_id="sha256:" + "c" * 64)

    def test_infrastructure_has_real_first_party_identity_and_component_label(self):
        for component, title in (("postgres", "ThreatLens PostgreSQL"), ("redis", "ThreatLens Redis")):
            with self.subTest(component=component):
                scan, sbom = deepcopy(self.scan), deepcopy(self.sbom)
                image = IMAGE.replace("backend", component)
                scan["ArtifactName"] = sbom["name"] = image
                scan["Metadata"]["RepoDigests"] = [image]
                scan["Metadata"]["ImageConfig"]["config"]["Labels"] = {
                    "org.opencontainers.image.title": title, "io.threatlens.component": component,
                }
                sbom["packages"][-1]["name"] = image
                sbom["packages"][-1]["externalRefs"][0]["referenceLocator"] = self.purl.replace("backend", component)
                result = images.inventory(scan, sbom, self.policy, image=image, platform="linux/amd64", today=TODAY)
                self.assertEqual(result["subject"]["kind"], "first_party_infrastructure_platform_digest")
                scan["Metadata"]["ImageConfig"]["config"]["Labels"].pop("io.threatlens.component")
                with self.assertRaisesRegex(ValueError, "first-party"):
                    images.inventory(scan, sbom, self.policy, image=image, platform="linux/amd64", today=TODAY)

    def test_registry_sbom_and_scan_cannot_borrow_another_arch_repository_or_digest(self):
        for wrong in ("arch", "repository", "digest", "metadata_digest"):
            with self.subTest(wrong=wrong):
                scan, sbom = deepcopy(self.scan), deepcopy(self.sbom)
                if wrong == "metadata_digest":
                    scan["Metadata"]["RepoDigests"] = [IMAGE.replace("a" * 64, "b" * 64)]
                else:
                    original, replacement = {"arch": ("arch=amd64", "arch=arm64"),
                        "repository": ("patriksi%2Fthreatlens-backend", "another%2Fthreatlens-backend"),
                        "digest": ("a" * 64, "b" * 64)}[wrong]
                    sbom["packages"][-1]["externalRefs"][0]["referenceLocator"] = self.purl.replace(original, replacement)
                with self.assertRaises(ValueError):
                    images.inventory(scan, sbom, self.policy, image=IMAGE, platform="linux/amd64", today=TODAY)

    def test_upstream_requires_explicit_mode_and_cannot_borrow_first_party_disposition(self):
        image = "docker.io/library/postgres@sha256:" + "a" * 64
        self.scan["ArtifactName"] = self.sbom["name"] = image
        self.scan["Metadata"]["RepoDigests"] = [image]
        self.scan["Metadata"]["ImageConfig"]["config"]["Labels"] = {}
        self.sbom["packages"][-1] = {"name": image, "externalRefs": [{"referenceType": "purl",
            "referenceLocator": "pkg:oci/postgres@sha256:" + "a" * 64 + "?arch=amd64&repository_url=docker.io%2Flibrary%2Fpostgres"}]}
        with self.assertRaises(ValueError):
            images.inventory(self.scan, self.sbom, self.policy, image=image, platform="linux/amd64", today=TODAY)
        self.exception(image_component="postgres")
        result = images.inventory(self.scan, self.sbom, self.policy, image=image, platform="linux/amd64",
                                  today=TODAY, upstream_component="postgres")
        self.assertEqual(result["subject"]["kind"], "upstream_platform_digest")
        self.assertEqual(result["blocking_findings"], 1)
        self.scan["Metadata"]["ImageConfig"]["config"]["Labels"] = {"org.opencontainers.image.title": "ThreatLens PostgreSQL"}
        with self.assertRaisesRegex(ValueError, "relabeled"):
            images.inventory(self.scan, self.sbom, self.policy, image=image, platform="linux/amd64",
                             today=TODAY, upstream_component="postgres")


class SecretScanTests(unittest.TestCase):
    def test_only_coordinates_are_retained_even_if_scanner_redaction_fails(self):
        result = secrets.sanitized_report([{
            "RuleID": "fixture", "File": "synthetic.txt", "StartLine": 2,
            "Secret": "do-not-retain", "Match": "do-not-retain", "Message": "do-not-retain",
            "Description": "do-not-retain", "Commit": "a" * 40,
        }])
        self.assertNotIn("do-not-retain", json.dumps(result))
        self.assertEqual(result[0]["StartLine"], 2)

    def test_malformed_findings_are_rejected(self):
        for value in (None, {}, ["bad"], [{"File": "fixture"}]):
            with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                secrets.sanitized_report(value)

    def test_scan_failure_is_not_an_empty_pass_and_raw_output_is_withheld(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(
            secrets, "commit", return_value="a" * 40,
        ), patch.object(secrets.subprocess, "run", return_value=subprocess.CompletedProcess(
            [], 2, b"private-token", b"private-token",
        )), self.assertRaisesRegex(RuntimeError, "raw output withheld") as caught:
            secrets.scan(repository=Path(temporary), executable="gitleaks", output=Path(temporary) / "out.json",
                         base=None, history=False)
        self.assertNotIn("private-token", str(caught.exception))

    def test_status_finding_disagreement_is_rejected(self):
        def scanner(command, **kwargs):
            Path(command[command.index("--report-path") + 1]).write_text("[]")
            return subprocess.CompletedProcess(command, 1, b"", b"")

        with tempfile.TemporaryDirectory() as temporary, patch.object(
            secrets, "commit", return_value="a" * 40,
        ), patch.object(secrets.subprocess, "run", side_effect=scanner), self.assertRaisesRegex(
            ValueError, "disagrees",
        ):
            secrets.scan(repository=Path(temporary), executable="gitleaks", output=Path(temporary) / "out.json",
                         base=None, history=False)

    def test_full_history_and_changes_cannot_be_combined(self):
        with self.assertRaises(ValueError):
            secrets.scan(repository=Path("."), executable="gitleaks", output=Path("unused"),
                         base="HEAD^", history=True)


if __name__ == "__main__":
    unittest.main()
