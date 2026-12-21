"""Vendor evidence is immutable, read-only and separate from owned publication."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import capture_upstream_redis as capture
from security import external_redis as vendor
from security.image_registry import RegistryError, repository
from security_image_fixtures import VendorRegistryFixture, digest, upstream_records, write_vendor_set


class Response:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        return self.value[:size]


class HubModel:
    def __init__(self, record, fixture):
        self.record, self.fixture, self.requests = record, fixture, []
        self.challenge = 'Bearer realm="https://auth.docker.io/token",service="registry.docker.io",scope="repository:library/redis:pull"'

    def open(self, request, timeout):
        self.requests.append(request)
        if request.full_url.startswith("https://auth.docker.io/token?"):
            return Response(json.dumps({"token": "synthetic-upstream-read"}).encode())
        if not request.get_header("Authorization"):
            headers = Message()
            headers["Www-Authenticate"] = self.challenge
            raise HTTPError(request.full_url, 401, "synthetic denied", headers, None)
        identity = request.full_url.rsplit("/", 1)[1]
        resolved = self.fixture.resolve(self.record, "linux/amd64")
        return Response(resolved.index if identity == resolved.subject["index_digest"] else resolved.manifest)


class ScannerModel:
    def __init__(self, registry, record):
        self.registry, self.record, self.calls = registry, record, []
        self.change = self.failed_format = None

    def run(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if command[1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "Version: 0.76.2\n", "")
        platform = command[command.index("--platform") + 1]
        resolved = self.registry.resolve(self.record, platform)
        scan, sbom = upstream_records(platform, command[-1], resolved.subject["config_digest"])
        if self.change == "config":
            scan["Metadata"]["ImageID"] = digest("different-config")
        elif self.change == "architecture":
            scan["Metadata"]["ImageConfig"]["architecture"] = "arm64" if platform.endswith("amd64") else "amd64"
        elif self.change == "first-party-label":
            scan["Metadata"]["ImageConfig"]["config"]["Labels"] = {"org.opencontainers.image.title": "ThreatLens Redis"}
        elif self.change == "blocking":
            scan["Results"] = [{"Target": "vendor-runtime", "Vulnerabilities": [{"VulnerabilityID": "CVE-2026-0001",
                "PkgName": "synthetic", "InstalledVersion": "1", "FixedVersion": "2", "Severity": "HIGH"}]}]
        elif self.change == "unfixed":
            scan["Results"] = [{"Target": "vendor-runtime", "Vulnerabilities": [{"VulnerabilityID": "CVE-2026-0002",
                "PkgName": "synthetic", "InstalledVersion": "1", "Severity": "LOW"}]}]
        elif self.change == "spdx":
            sbom["packages"][0]["externalRefs"][0]["referenceLocator"] += "&arch=wrong"
        name = command[command.index("--format") + 1]
        Path(command[command.index("--output") + 1]).write_text(json.dumps(scan if name == "json" else sbom))
        return subprocess.CompletedProcess(command, 2 if name == self.failed_format else 0, "private upstream diagnostic", "")


class ExternalRedisTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.policy = self.root / "policy.json"
        self.policy.write_text(json.dumps({"schema_version": 1, "exceptions": []}))
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        self.config = write_vendor_set(self.root, self.evidence, self.policy)
        self.record = vendor.dependency(self.config)
        self.registry = VendorRegistryFixture(self.evidence)
        self.scanner = ScannerModel(self.registry, self.record)

    def tearDown(self):
        self.temporary.cleanup()

    def collect(self, **options):
        return capture.capture(platform="linux/amd64", output=self.root / "output", policy=self.policy,
                               config=self.config, registry=self.registry, runner=self.scanner.run, **options)

    def test_anonymous_registry_reads_are_scoped_and_never_receive_project_credentials(self):
        hub = HubModel(self.record, self.registry)
        with patch.dict(os.environ, {"REGISTRY_USERNAME": "synthetic-private-user", "REGISTRY_PASSWORD": "synthetic-private-password"}):
            result = vendor.UpstreamRegistry(opener=hub).resolve(self.record, "linux/amd64")
        self.assertEqual(result.subject["image"], "docker.io/library/redis@" + self.record["platforms"]["linux/amd64"])
        self.assertEqual(len(hub.requests), 4)
        self.assertTrue(all(request.get_method() == "GET" for request in hub.requests))
        self.assertIsNone(hub.requests[1].get_header("Authorization"))
        self.assertIn("scope=repository%3Alibrary%2Fredis%3Apull", hub.requests[1].full_url)
        self.assertTrue(all("Basic" not in str(request.headers) for request in hub.requests))

    def test_foreign_token_authorities_and_broader_scopes_are_rejected_before_credentials(self):
        for challenge in ('Bearer realm="https://example.test/token",service="registry.docker.io"',
                          'Bearer realm="https://auth.docker.io/token",service="registry.docker.io",scope="repository:library/redis:push"'):
            hub = HubModel(self.record, self.registry)
            hub.challenge = challenge
            with self.subTest(challenge=challenge), self.assertRaises(RegistryError):
                vendor.UpstreamRegistry(opener=hub).resolve(self.record, "linux/amd64")
            self.assertEqual(len(hub.requests), 1)

    def test_wrong_bytes_missing_platform_and_malformed_config_are_not_vendor_identity(self):
        resolved = self.registry.resolve(self.record, "linux/amd64")
        for change in ("bytes", "duplicate", "missing", "configuration"):
            record = copy.deepcopy(self.record)
            index, manifest = json.loads(resolved.index), json.loads(resolved.manifest)
            if change == "bytes":
                raw_index, raw_manifest = resolved.index + b" ", resolved.manifest
            elif change in {"duplicate", "missing"}:
                if change == "duplicate":
                    index["manifests"].append(copy.deepcopy(index["manifests"][0]))
                else:
                    index["manifests"] = index["manifests"][1:]
                raw_index, raw_manifest = json.dumps(index).encode(), resolved.manifest
                record["image"] = record["image"].rsplit("@", 1)[0] + "@sha256:" + hashlib.sha256(raw_index).hexdigest()
            else:
                manifest["config"] = []
                raw_manifest = json.dumps(manifest).encode()
                identity = "sha256:" + hashlib.sha256(raw_manifest).hexdigest()
                record["platforms"]["linux/amd64"] = index["manifests"][0]["digest"] = identity
                raw_index = json.dumps(index).encode()
                record["image"] = record["image"].rsplit("@", 1)[0] + "@sha256:" + hashlib.sha256(raw_index).hexdigest()
            with self.subTest(change=change), self.assertRaises(RegistryError):
                vendor.resolve_documents(record, "linux/amd64", raw_index, raw_manifest)

    def test_config_cannot_relabel_a_project_or_mutable_image_as_official_redis(self):
        original = json.loads(self.config.read_text())
        for image in ("redis:7.4.12-bookworm", "ghcr.io/patriksi/threatlens-redis@" + digest("owned"),
                      self.record["image"].replace("bookworm", "alpine3.22")):
            value = copy.deepcopy(original)
            value["external_dependencies"]["redis"]["image"] = image
            self.config.write_text(json.dumps(value))
            with self.subTest(image=image), self.assertRaises(ValueError):
                vendor.dependency(self.config)
        with self.assertRaises(ValueError):
            repository("redis")

    def test_capture_retains_vendor_receipts_without_any_project_version_or_attestation(self):
        with patch.dict(os.environ, {"TRIVY_IGNORE_UNFIXED": "true", "TRIVY_SCANNERS": "secret"}):
            result = self.collect()
        self.assertTrue(result["passed"])
        self.assertEqual(result["subject"]["kind"], "upstream_platform_digest")
        self.assertNotIn("app_version", result["subject"])
        commands = [command for command, _ in self.scanner.calls if "--format" in command]
        self.assertEqual(len(commands), 2)
        for command, options in self.scanner.calls:
            self.assertFalse(any(key.startswith("TRIVY_") for key in options["env"]))
            if "--format" in command:
                self.assertIn("--ignore-unfixed=false", command)
                self.assertEqual(command[command.index("--image-src") + 1], "remote")
                self.assertEqual(command[-1], result["subject"]["image"])
        self.assertTrue((self.root / "output/upstream-index.json").exists())
        self.assertTrue((self.root / "output/upstream-manifest.json").exists())

    def test_typed_local_storage_ids_keep_configuration_platform_and_index_distinct(self):
        for platform in vendor.PLATFORMS:
            subject = self.registry.resolve(self.record, platform).subject
            for kind, field, media in (("config_digest", "config_digest", None),
                                       ("platform_manifest_digest", "platform_digest", next(iter(vendor.MANIFEST_MEDIA))),
                                       ("index_digest", "index_digest", next(iter(vendor.INDEX_MEDIA)))):
                row = {"Id": subject[field], "Os": "linux", "Architecture": platform.split("/")[1]}
                if media:
                    row.update(Descriptor={"digest": subject[field], "mediaType": media},
                               RepoDigests=["redis@" + subject["index_digest"]])
                result = vendor.bind_local_image(row, subject)
                with self.subTest(platform=platform, kind=kind):
                    self.assertEqual(result["docker_image_id"], subject[field])
                    self.assertEqual(result["docker_identity_kind"], kind)
                    self.assertEqual(result["registry_config_digest"], subject["config_digest"])
                    self.assertEqual(result["registry_platform_digest"], subject["platform_digest"])
                    self.assertEqual(result["registry_index_digest"], subject["index_digest"])

    def test_index_storage_requires_descriptor_repository_and_observed_platform_proof(self):
        subject = self.registry.resolve(self.record, "linux/amd64").subject
        original = {"Id": subject["index_digest"], "Os": "linux", "Architecture": "amd64",
                    "Descriptor": {"digest": subject["index_digest"], "mediaType": "application/vnd.oci.image.index.v1+json"},
                    "RepoDigests": ["redis@" + subject["index_digest"]]}
        changes = {
            "foreign-id": {"Id": digest("foreign")}, "missing-descriptor": {"Descriptor": None},
            "foreign-descriptor": {"Descriptor": {"digest": digest("foreign"), "mediaType": "application/vnd.oci.image.index.v1+json"}},
            "mismatched-descriptor": {"Descriptor": {"digest": subject["platform_digest"], "mediaType": "application/vnd.oci.image.manifest.v1+json"}},
            "wrong-type": {"Descriptor": {"digest": subject["index_digest"], "mediaType": "application/vnd.oci.image.manifest.v1+json"}},
            "malformed-type": {"Descriptor": {"digest": subject["index_digest"], "mediaType": []}},
            "missing-repository": {"RepoDigests": []}, "foreign-repository": {"RepoDigests": ["example.test/redis@" + subject["index_digest"]]},
            "wrong-arch": {"Architecture": "arm64"}, "wrong-os": {"Os": "windows"},
            "legacy-contradiction": {"Id": subject["config_digest"], "RepoDigests": ["redis@" + digest("unrelated")]},
        }
        for name, changeset in changes.items():
            with self.subTest(change=name), self.assertRaises(ValueError):
                vendor.bind_local_image({**copy.deepcopy(original), **changeset}, subject)

    def test_capture_binds_modern_docker_index_without_relabeling_it_as_config(self):
        subject = self.registry.resolve(self.record, "linux/amd64").subject
        observed = {"Id": subject["index_digest"], "Os": "linux", "Architecture": "amd64",
                    "Descriptor": {"digest": subject["index_digest"], "mediaType": "application/vnd.oci.image.index.v1+json"},
                    "RepoDigests": ["redis@" + subject["index_digest"]]}
        result = self.collect(local_inspection=observed)
        self.assertTrue(result["passed"])
        self.assertEqual(result["local_binding"]["docker_identity_kind"], "index_digest")
        self.assertEqual(result["local_binding"]["docker_image_id"], subject["index_digest"])
        self.assertEqual(result["subject"]["config_digest"], subject["config_digest"])

    def test_configuration_architecture_spdx_or_first_party_label_mismatch_is_rejected(self):
        for change in ("config", "architecture", "spdx", "first-party-label"):
            self.scanner.change = change
            with self.subTest(change=change):
                output = self.root / change
                result = capture.capture(platform="linux/amd64", output=output, policy=self.policy,
                                         config=self.config, registry=self.registry, runner=self.scanner.run)
                self.assertFalse(result["passed"])
                self.assertNotIn("private upstream diagnostic", (output / "capture.json").read_text())

    def test_scanner_failure_retains_both_formats_and_cannot_pass_policy(self):
        self.scanner.failed_format = "json"
        result = self.collect()
        self.assertFalse(result["passed"])
        self.assertEqual(len(result["formats"]), 2)
        self.assertTrue(all(row["output"]["present"] for row in result["formats"]))
        self.assertFalse(result["vulnerability_policy_evaluated"])

    def test_blocking_findings_and_optional_unfixed_triage_keep_their_raw_inventory(self):
        self.scanner.change = "blocking"
        result = self.collect()
        self.assertTrue(result["capture_passed"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["blocking_findings"], 1)
        self.scanner.change = "unfixed"
        for strict in (False, True):
            result = capture.capture(platform="linux/amd64", output=self.root / str(strict), policy=self.policy,
                                     config=self.config, registry=self.registry, runner=self.scanner.run, require_triage=strict)
            self.assertEqual(result["passed"], not strict)
            self.assertEqual(result["blocking_findings"], 0)
            self.assertEqual(result["unreviewed_findings"], 1)

    def test_existing_or_symlinked_artifacts_and_wrong_observed_runtime_are_not_reused(self):
        self.assertTrue(self.collect()["passed"])
        with self.assertRaises(ValueError):
            self.collect()
        result = capture.capture(platform="linux/amd64", output=self.root / "wrong-runtime", policy=self.policy,
                                 config=self.config, registry=self.registry, runner=self.scanner.run,
                                 local_inspection={"Id": digest("different-runtime"), "Os": "linux", "Architecture": "amd64"})
        self.assertFalse(result["passed"])
        self.assertFalse((self.root / "wrong-runtime/scan.json").exists())
        alias = self.root / "alias"
        alias.symlink_to(self.root / "output", target_is_directory=True)
        with self.assertRaises(ValueError):
            capture.capture(platform="linux/amd64", output=alias, policy=self.policy,
                            config=self.config, registry=self.registry, runner=self.scanner.run)

    def test_prewrite_dependency_binds_both_platforms_and_every_raw_hash(self):
        result = vendor.retained_dependency(self.evidence, self.policy, self.config)
        self.assertFalse(result["managed_by_threatlens"])
        self.assertEqual(set(result["subjects"]), set(vendor.PLATFORMS))
        for platform, row in result["subjects"].items():
            self.assertEqual(row["image"], "docker.io/library/redis@" + self.record["platforms"][platform])
            self.assertEqual(len(row["evidence_sha256"]), 6)
        (self.evidence / "upstream-redis-linux-arm64/upstream-manifest.json").write_text("{}")
        with self.assertRaises(RegistryError):
            vendor.retained_dependency(self.evidence, self.policy, self.config)


if __name__ == "__main__":
    unittest.main()
