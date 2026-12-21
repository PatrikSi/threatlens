"""Publication must not confuse component source identities or skip a source asset."""
import sys
import io
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from distribution.verify_application_sources import ARTIFACTS, bind_shared_source, valid_artifact, verify_all, verify_component


class ApplicationSourceGateTests(unittest.TestCase):
    def artifact(self, component):
        prefix, name, _ = ARTIFACTS[component]
        return {"url": "https://github.com/PatrikSi/threatlens/releases/download/" + prefix + "a" * 12 + "/" + name,
                "source_manifest_sha256": "a" * 64, "sha256": "b" * 64, "bytes": 123}

    def test_components_require_their_own_namespace_and_manifest(self):
        for component in ARTIFACTS:
            self.assertTrue(valid_artifact(self.artifact(component), component))
            other = "web" if component == "backend" else "backend"
            self.assertFalse(valid_artifact(self.artifact(other), component))
            self.assertFalse(valid_artifact({**self.artifact(component), "source_manifest_sha256": "c" * 64}, component))

    def test_credentials_temporary_urls_and_arbitrary_repositories_fail(self):
        artifact = self.artifact("web")
        for url in (artifact["url"] + "?token=bad", artifact["url"] + "#fragment",
                    artifact["url"].replace("https:", "http:"),
                    artifact["url"].replace("github.com", "github.com.evil.invalid"),
                    artifact["url"].replace("PatrikSi/threatlens", "other/project"),
                    artifact["url"].replace("github.com", "user:password@github.com")):
            with self.subTest(url=url):
                self.assertFalse(valid_artifact({**artifact, "url": url}, "web"))

    def test_missing_oversized_or_bool_byte_counts_fail(self):
        artifact = self.artifact("backend")
        for size in (0, -1, True, 2_000_000_001, "123"):
            with self.subTest(size=size):
                self.assertFalse(valid_artifact({**artifact, "bytes": size}, "backend"))
        self.assertFalse(valid_artifact({}, "backend"))

    def test_stale_lock_and_wrong_anonymous_download_bytes_fail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            lock = root / ARTIFACTS["web"][2]
            lock.parent.mkdir(parents=True)
            lock.write_bytes(b"synthetic reviewed source lock")
            record = self.artifact("web")
            with self.assertRaisesRegex(ValueError, "stale"):
                verify_component(record, "web", root=root)
            manifest = hashlib.sha256(lock.read_bytes()).hexdigest()
            record.update(source_manifest_sha256=manifest, bytes=1)
            record["url"] = record["url"].replace("a" * 12, manifest[:12])
            headers = []
            def opened(request, timeout):
                headers.append(dict(request.header_items()))
                return io.BytesIO(b"x")
            with patch("distribution.verify_application_sources.urllib.request.build_opener",
                       return_value=SimpleNamespace(open=opened)), \
                    patch.dict("os.environ", {"GITHUB_TOKEN": "synthetic inactive token"}):
                with self.assertRaisesRegex(ValueError, "bytes differ"):
                    verify_component(record, "web", root=root)
            self.assertFalse(any(key.lower() == "authorization" for key in headers[0]))

    def test_individually_valid_pg_assets_cannot_substitute_for_backend_dependency(self):
        from distribution.public_source import valid_artifact as valid_pg
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "config/releases/postgres-source-packages.json"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"reviewed canonical PG source manifest")
            manifest = hashlib.sha256(path.read_bytes()).hexdigest()
            pg = {"url": "https://github.com/PatrikSi/threatlens/releases/download/sources-postgres-16.16-" + manifest[:12]
                         + "/postgres-16.16-apt-sources.zip", "source_manifest_sha256": manifest, "sha256": "a" * 64, "bytes": 123}
            other = {**pg, "sha256": "b" * 64}
            self.assertTrue(valid_pg(pg))
            self.assertTrue(valid_pg(other))
            backend = root / ARTIFACTS["backend"][2]
            backend.write_text(json.dumps({"shared_pg_artifact": other, "shared_pg_source_manifest_sha256": manifest}))
            with self.assertRaisesRegex(ValueError, "artifact differs"):
                bind_shared_source(pg, root=root)
            backend.write_text(json.dumps({"shared_pg_artifact": pg, "shared_pg_source_manifest_sha256": "c" * 64}))
            with self.assertRaisesRegex(ValueError, "manifest differs"):
                bind_shared_source(pg, root=root)
            backend.write_text(json.dumps({"shared_pg_artifact": pg, "shared_pg_source_manifest_sha256": manifest}))
            bind_shared_source(pg, root=root)

    def test_url_objects_fail_cleanly_for_both_asset_validators(self):
        from distribution.public_source import valid_artifact as valid_pg
        for url in ({"url": "https://github.com"}, [], 123, None, b"https://github.com"):
            with self.subTest(url=url):
                self.assertFalse(valid_artifact({**self.artifact("web"), "url": url}, "web"))
                self.assertFalse(valid_pg({"url": url}))

    def test_unknown_components_and_partial_delivery_fail_before_network(self):
        for records in ({}, {"backend": self.artifact("backend")}, {"redis": self.artifact("web")}):
            with self.subTest(records=records), self.assertRaises(ValueError):
                verify_all(records)
        with self.assertRaises(ValueError):
            verify_component(self.artifact("web"), "redis")


if __name__ == "__main__":
    unittest.main()
