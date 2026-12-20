from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import capture_image_evidence as capture
from security.image_registry import RegistryError
from security_image_fixtures import COMMIT, VERSION, digest, records


class RegistryModel:
    def __init__(self):
        self.fail = False
        self.calls = []

    def platform_subject(self, component, identity, platform):
        self.calls.append((component, identity, platform))
        if self.fail:
            raise RegistryError("synthetic-private-diagnostic")
        return {"component": component, "platform": platform,
                "image": f"ghcr.io/patriksi/threatlens-{component}@{identity}",
                "config_digest": digest("configuration"), "app_version": VERSION, "vcs_ref": COMMIT}


class ScannerModel:
    def __init__(self):
        self.commands = []
        self.environments = []
        self.version = "0.76.2"
        self.fail_format = self.timeout_format = self.missing_format = self.invalid_format = None
        self.mismatch = None
        self.vulnerable = False

    def run(self, command, **kwargs):
        self.commands.append(command)
        self.environments.append(kwargs["env"])
        if command[1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "Version: " + self.version + "\n", "")
        image, platform = command[-1], command[command.index("--platform") + 1]
        component = image.split("threatlens-", 1)[1].split("@", 1)[0]
        scan, sbom = records(component, platform, image, digest("configuration"))
        scan["Metadata"]["RepoDigests"] = [image]
        if self.vulnerable:
            scan["Results"] = [{"Target": "synthetic-package", "Vulnerabilities": [
                {"VulnerabilityID": "CVE-2026-0001", "PkgName": "synthetic", "InstalledVersion": "1",
                 "Severity": "CRITICAL", "FixedVersion": "2"},
                {"VulnerabilityID": "CVE-2026-0002", "PkgName": "synthetic", "InstalledVersion": "1",
                 "Severity": "LOW"}]}]
        if self.mismatch == "config":
            scan["Metadata"]["ImageID"] = digest("other-configuration")
        elif self.mismatch == "version":
            scan["Metadata"]["ImageConfig"]["config"]["Labels"]["org.opencontainers.image.version"] = "0.1.0"
        elif self.mismatch == "platform":
            scan["Metadata"]["ImageConfig"]["architecture"] = "arm64"
        elif self.mismatch == "sbom":
            sbom["packages"][0]["externalRefs"][0]["referenceLocator"] += "-different"
        format_name = command[command.index("--format") + 1]
        path = Path(command[command.index("--output") + 1])
        if format_name != self.missing_format:
            path.write_text("partial raw diagnostic" if format_name == self.invalid_format
                            else json.dumps(scan if format_name == "json" else sbom))
        if format_name == self.timeout_format:
            raise subprocess.TimeoutExpired(command, 360, "synthetic-private-diagnostic")
        return subprocess.CompletedProcess(command, 2 if format_name == self.fail_format else 0,
                                           "synthetic-private-diagnostic", "synthetic-private-diagnostic")


class ImageCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.registry, self.scanner = RegistryModel(), ScannerModel()
        self.image = "ghcr.io/patriksi/threatlens-postgres@" + digest("manifest")

    def run_capture(self, **kwargs):
        return capture.capture(image=kwargs.pop("image", self.image), platform=kwargs.pop("platform", "linux/amd64"),
                               output=kwargs.pop("output", self.root / "out"),
                               registry=self.registry, runner=self.scanner.run, **kwargs)

    def test_exact_remote_leaf_subject_receives_both_complete_formats(self):
        result = self.run_capture()
        self.assertTrue(result["passed"])
        self.assertFalse(result["vulnerability_policy_evaluated"])
        self.assertEqual(len(result["formats"]), 2)
        self.assertEqual(len(self.registry.calls), 1)
        self.assertTrue(all(entry["output"]["present"] and len(entry["output"]["sha256"]) == 64
                            for entry in result["formats"]))

    def test_inherited_weakening_environment_and_local_configuration_cannot_filter_scan(self):
        injected = {"TRIVY_IGNORE_UNFIXED": "true", "TRIVY_SEVERITY": "UNKNOWN", "TRIVY_SCANNERS": "secret",
                    "TRIVY_CONFIG": "/tmp/untrusted.yaml", "TRIVY_IGNOREFILE": "/tmp/untrusted-ignore",
                    "TRIVY_SKIP_FILES": "**", "TRIVY_EXIT_CODE": "0", "TRIVY_PLATFORM": "linux/arm64",
                    "TRIVY_USERNAME": "untrusted-user", "DOCKER_CONFIG": "/tmp/explicit-docker-login"}
        (self.root / "trivy.yaml").write_text("severity: [UNKNOWN]\n")
        (self.root / ".trivyignore").write_text("CVE-*\n")
        with patch.dict(os.environ, injected):
            result = self.run_capture(cache_dir=self.root / "cache", skip_db_update=True)
        self.assertTrue(result["passed"])
        self.assertTrue(all(not any(key.startswith("TRIVY_") for key in env) for env in self.scanner.environments))
        for command, environment in zip(self.scanner.commands[1:], self.scanner.environments[1:], strict=True):
            self.assertEqual(environment["DOCKER_CONFIG"], injected["DOCKER_CONFIG"])
            for name, value in (("--image-src", "remote"), ("--platform", "linux/amd64"),
                                ("--scanners", "vuln"), ("--ignorefile", os.devnull),
                                ("--severity", "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL"), ("--exit-code", "0")):
                self.assertEqual(command[command.index(name) + 1], value)
            self.assertIn("--ignore-unfixed=false", command)
            self.assertIn("--list-all-pkgs", command)
            self.assertIn("--skip-db-update", command)
            self.assertIn("--skip-java-db-update", command)
            self.assertEqual(Path(command[command.index("--config") + 1]).read_text(), "{}\n")

    def test_fixable_and_unfixed_findings_are_captured_before_separate_policy_gate(self):
        self.scanner.vulnerable = True
        result = self.run_capture()
        self.assertTrue(result["passed"])
        self.assertEqual(result["counts"], {"CRITICAL": 1, "LOW": 1})
        self.assertEqual(len(json.loads((self.root / "out/scan.json").read_text())["Results"][0]["Vulnerabilities"]), 2)

    def test_scanner_nonzero_retains_raw_outputs_and_attempts_other_format(self):
        self.scanner.fail_format = "json"
        result = self.run_capture()
        self.assertFalse(result["passed"])
        self.assertEqual([entry["exit_code"] for entry in result["formats"]], [2, 0])
        self.assertTrue(all(entry["output"]["present"] for entry in result["formats"]))
        self.assertNotIn("synthetic-private-diagnostic", json.dumps(result))

    def test_timeout_keeps_written_raw_output_and_attempts_other_format(self):
        self.scanner.timeout_format = "json"
        result = self.run_capture()
        self.assertFalse(result["passed"])
        self.assertEqual(result["formats"][0]["error"], "TimeoutExpired")
        self.assertEqual(result["formats"][1]["exit_code"], 0)
        self.assertTrue(result["formats"][0]["output"]["present"])

    def test_missing_and_invalid_raw_outputs_are_not_empty_successes(self):
        for mode in ("missing_format", "invalid_format"):
            with self.subTest(mode=mode):
                setattr(self.scanner, mode, "json")
                self.assertFalse(self.run_capture(output=self.root / mode)["passed"])
                setattr(self.scanner, mode, None)

    def test_configuration_platform_version_and_spdx_mismatches_fail_closed(self):
        for mismatch in ("config", "version", "platform", "sbom"):
            with self.subTest(mismatch=mismatch):
                self.scanner.mismatch = mismatch
                self.assertFalse(self.run_capture(output=self.root / mismatch)["passed"])

    def test_mutable_local_foreign_or_index_subjects_do_not_start_scanner(self):
        for image in ("ghcr.io/patriksi/threatlens-postgres:latest", "threatlens-postgres:dev",
                      "docker.io/library/postgres@" + digest("manifest")):
            with self.subTest(image=image):
                self.assertFalse(self.run_capture(image=image, output=self.root / digest(image)[7:])["passed"])
                self.assertEqual(self.scanner.commands, [])
        self.registry.fail = True
        self.assertFalse(self.run_capture()["passed"])
        self.assertEqual(self.scanner.commands, [])

    def test_wrong_scanner_version_cannot_create_scan_artifacts(self):
        self.scanner.version = "0.76.1"
        self.assertFalse(self.run_capture()["passed"])
        self.assertEqual(len(self.scanner.commands), 1)
        self.assertFalse((self.root / "out/scan.json").exists())

    def test_existing_evidence_is_not_reused_or_overwritten(self):
        self.assertTrue(self.run_capture()["passed"])
        original = (self.root / "out/capture.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "Existing"):
            self.run_capture()
        self.assertEqual((self.root / "out/capture.json").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
