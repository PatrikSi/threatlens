from __future__ import annotations

import hashlib
import io
import json
import sys
import unittest
from http.client import BadStatusLine, IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security.image_registry import Registry, RegistryError, TransientRegistryError


class Response(io.BytesIO):
    def __init__(self, value, headers=None):
        super().__init__(value)
        self.headers = headers or {}


class Opener:
    def __init__(self, responses):
        self.responses, self.requests = responses, []

    def open(self, request, **kwargs):
        self.requests.append(request)
        result = self.responses[request.full_url]
        if isinstance(result, list):
            result = result.pop(0)
        if isinstance(result, Exception):
            raise result
        return Response(*result)


def encoded(document):
    raw = json.dumps(document).encode()
    identity = "sha256:" + hashlib.sha256(raw).hexdigest()
    return identity, (raw, {"Docker-Content-Digest": identity})


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.root = "https://ghcr.io/v2/patriksi/threatlens-postgres/"
        self.config = {"os": "linux", "architecture": "amd64", "config": {"Labels": {
            "org.opencontainers.image.title": "ThreatLens PostgreSQL", "io.threatlens.component": "postgres"}}}
        self.rebuild()

    def rebuild(self, duplicate=False):
        config_digest, config = encoded(self.config)
        self.platform_digest, manifest = encoded({"schemaVersion": 2, "config": {"digest": config_digest}})
        row = {"digest": self.platform_digest, "platform": {"os": "linux", "architecture": "amd64"}}
        self.index_digest, index = encoded({"schemaVersion": 2, "manifests": [row, row] if duplicate else [row]})
        self.urls = {self.root + "manifests/main": index,
                     self.root + "manifests/" + self.platform_digest: manifest,
                     self.root + "blobs/" + config_digest: config}
        self.config_url = self.root + "blobs/" + config_digest
        self.opener = Opener(self.urls)

    def registry(self, **kwargs):
        return Registry(opener=self.opener, username="", password="", **kwargs)

    def test_exact_index_platform_and_configuration_identity_are_verified(self):
        result = self.registry().resolve("postgres", "main", "linux/amd64")
        self.assertEqual(result["image"], "ghcr.io/patriksi/threatlens-postgres@" + self.platform_digest)
        self.assertEqual(result["index_digest"], self.index_digest)

    def test_duplicate_platform_or_other_configuration_architecture_is_rejected(self):
        self.rebuild(duplicate=True)
        with self.assertRaises(RegistryError):
            self.registry().resolve("postgres", "main", "linux/amd64")
        self.config["architecture"] = "arm64"
        self.rebuild()
        with self.assertRaises(RegistryError):
            self.registry().resolve("postgres", "main", "linux/amd64")

    def test_malformed_platform_lists_cannot_be_treated_as_missing_or_valid_subjects(self):
        for members in (None, {}, "synthetic-private-response", 42, True):
            with self.subTest(members=members):
                _, document = encoded({"schemaVersion": 2, "manifests": members})
                self.urls[self.root + "manifests/main"] = document
                with self.assertRaises(RegistryError) as caught:
                    self.registry().resolve("postgres", "main", "linux/amd64")
                self.assertNotIn("synthetic-private-response", str(caught.exception))

    def test_matching_platform_requires_a_string_digest(self):
        for digest in (None, [], {}, 42, "sha256:invalid"):
            with self.subTest(digest=digest):
                _, document = encoded({"schemaVersion": 2, "manifests": [
                    {"digest": digest, "platform": {"os": "linux", "architecture": "amd64"}}]})
                self.urls[self.root + "manifests/main"] = document
                with self.assertRaises(RegistryError):
                    self.registry().resolve("postgres", "main", "linux/amd64")

    def test_malformed_config_descriptors_fail_with_sanitized_registry_errors(self):
        for config in (None, [], "synthetic-private-response", 42, True, {},
                       {"digest": None}, {"digest": []}, {"digest": 42}, {"digest": "sha256:invalid"}):
            with self.subTest(config=config):
                digest, document = encoded({"schemaVersion": 2, "config": config})
                self.urls[self.root + "manifests/" + digest] = document
                before = len(self.opener.requests)
                with self.assertRaises(RegistryError) as caught:
                    self.registry().platform_subject("postgres", digest, "linux/amd64")
                self.assertNotIn("synthetic-private-response", str(caught.exception))
                self.assertEqual(len(self.opener.requests) - before, 1, "Invalid descriptors must not trigger blob reads")

    def test_digest_linked_non_json_config_never_exports_response_text(self):
        raw = b"synthetic-private-response"
        config_digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        digest, document = encoded({"schemaVersion": 2, "config": {"digest": config_digest}})
        self.urls[self.root + "manifests/" + digest] = document
        self.urls[self.root + "blobs/" + config_digest] = (raw, {})
        with self.assertRaises(RegistryError) as caught:
            self.registry().platform_subject("postgres", digest, "linux/amd64")
        self.assertNotIn("synthetic-private-response", str(caught.exception))

    def test_first_party_infrastructure_labels_cannot_be_missing_or_cross_component(self):
        for labels in ({}, {"org.opencontainers.image.title": "ThreatLens Redis", "io.threatlens.component": "redis"}):
            self.config["config"]["Labels"] = labels
            self.rebuild()
            with self.assertRaises(RegistryError):
                self.registry().resolve("postgres", "main", "linux/amd64")

    def test_content_header_mismatch_is_not_a_valid_manifest(self):
        raw, _ = self.urls[self.root + "manifests/main"]
        self.urls[self.root + "manifests/main"] = (raw, {"Docker-Content-Digest": "sha256:" + "0" * 64})
        with self.assertRaises(RegistryError):
            self.registry().resolve("postgres", "main", "linux/amd64")

    def test_only_real_http404_is_absence_and_other_statuses_fail_closed(self):
        url = self.root + "manifests/main"
        self.urls[url] = HTTPError(url, 404, "not found", {}, None)
        self.assertIsNone(self.registry().manifest("ghcr.io/patriksi/threatlens-postgres", "main"))
        for status in (403, 408, 429, 500, 501, 502, 503, 504):
            self.urls[url] = HTTPError(url, status, "synthetic-private-response", {}, None)
            with self.assertRaises(RegistryError) as caught:
                self.registry().manifest("ghcr.io/patriksi/threatlens-postgres", "main")
            self.assertEqual(isinstance(caught.exception, TransientRegistryError), status not in {403, 501})
            self.assertNotIn("synthetic-private-response", str(caught.exception))

    def test_only_connection_interruptions_and_timeouts_are_transient_transport_errors(self):
        url = self.root + "manifests/main"
        for error, transient in ((ConnectionResetError(), True), (URLError(TimeoutError()), True),
                                 (IncompleteRead(b"synthetic-private-response"), True),
                                 (BadStatusLine("synthetic-private-response"), False),
                                 (URLError("synthetic-private-response"), False), (PermissionError(), False)):
            self.urls[url] = error
            with self.assertRaises(RegistryError) as caught:
                self.registry().manifest("ghcr.io/patriksi/threatlens-postgres", "main")
            self.assertEqual(isinstance(caught.exception, TransientRegistryError), transient)
            self.assertNotIn("synthetic-private-response", str(caught.exception))

    def test_credentials_cannot_follow_untrusted_authentication_authority(self):
        url = self.root + "manifests/main"
        self.urls[url] = HTTPError(url, 401, "auth", {"WWW-Authenticate":
            'Bearer realm="https://untrusted.example/token",service="ghcr.io"'}, None)
        registry = Registry(opener=self.opener, username="synthetic", password="synthetic-private")
        with self.assertRaises(RegistryError):
            registry.resolve("postgres", "main", "linux/amd64")
        self.assertEqual(len(self.opener.requests), 1)
        self.assertIsNone(self.opener.requests[0].get_header("Authorization"))

    def test_config_cdn_redirect_carries_no_registry_credentials(self):
        destination = "https://pkg-containers.githubusercontent.com/synthetic-config?signature=synthetic"
        self.urls[destination] = self.urls[self.config_url]
        self.urls[self.config_url] = HTTPError(self.config_url, 307, "redirect", {"Location": destination}, None)
        registry = self.registry()
        registry.tokens["ghcr.io/patriksi/threatlens-postgres"] = "synthetic-bearer"
        registry.resolve("postgres", "main", "linux/amd64")
        self.assertIsNone(self.opener.requests[-1].get_header("Authorization"))

    def test_unknown_blob_redirect_and_cross_namespace_input_are_rejected(self):
        self.urls[self.config_url] = HTTPError(self.config_url, 307, "redirect",
                                             {"Location": "https://untrusted.example/config"}, None)
        with self.assertRaises(RegistryError):
            self.registry().resolve("postgres", "main", "linux/amd64")
        with self.assertRaises(ValueError):
            self.registry().manifest("ghcr.io/another/threatlens-postgres", "main")

    def test_oversized_registry_response_is_rejected(self):
        self.urls[self.root + "manifests/main"] = (b" " * 2_097_153, {})
        with self.assertRaises(RegistryError):
            self.registry().resolve("postgres", "main", "linux/amd64")


if __name__ == "__main__":
    unittest.main()
