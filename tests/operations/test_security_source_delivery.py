"""Exact source delivery rejects substituted versions, bytes and unsafe members."""
from __future__ import annotations

import hashlib
import io
import gzip
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/distribution"))
from public_source import PublicAssetRedirects, valid_artifact, verify_archive, verify_public_source
from source_bundle import OfficialRedirects, collect, package, verify_sources
from source_metadata import ORIGINS, checksums, records, source_files, verify_metadata


def row(name, payload):
    return {"file": name, "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


class SourceDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / "packages/debian-trixie/pool/main/a/acl"
        self.directory.mkdir(parents=True)
        self.payload = b"synthetic source archive, never executed"
        self.original = row("acl_1.orig.tar.xz", self.payload)
        self.descriptor = ("Source: acl\nVersion: 1-1\nChecksums-Sha256:\n "
                           + self.original["sha256"] + " " + str(len(self.payload))
                           + " acl_1.orig.tar.xz\n").encode()
        self.source = {"source": "acl", "version": "1-1", "origin": "debian-trixie",
                       "directory": "pool/main/a/acl", "files": [self.original, row("acl_1-1.dsc", self.descriptor)]}
        self.lock = {"sources": [self.source]}
        (self.directory / self.original["file"]).write_bytes(self.payload)
        (self.directory / "acl_1-1.dsc").write_bytes(self.descriptor)

    def metadata_fixture(self):
        import lzma
        metadata = self.root / "metadata"
        metadata.mkdir()
        keys = {"debian-archive-keyring.gpg": b"synthetic public keyring", "postgres.gpg": b"synthetic PGDG keyring"}
        for name, payload in keys.items():
            (metadata / name).write_bytes(payload)
        indexes = {}
        listed = "".join(f" {item['sha256']} {item['size']} {item['file']}\n" for item in self.source["files"])
        source_text = ("Package: acl\nVersion: 1-1\nDirectory: pool/main/a/acl\nChecksums-Sha256:\n" + listed).encode()
        for origin, (base, suite, filename) in ORIGINS.items():
            directory = metadata / origin
            directory.mkdir()
            payload = gzip.compress(source_text) if filename.endswith(".gz") else lzma.compress(source_text)
            (directory / filename).write_bytes(payload)
            sha = hashlib.sha256(payload).hexdigest()
            release = ("-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\nCodename: " + suite
                       + "\nSHA256:\n " + sha + " " + str(len(payload)) + " main/source/" + filename
                       + "\n-----BEGIN PGP SIGNATURE-----\nSYNTHETIC\n").encode()
            (directory / "InRelease").write_bytes(release)
            key = "postgres.gpg" if origin == "pgdg" else "debian-archive-keyring.gpg"
            indexes[origin] = {"base_url": base, "suite": suite, "index": filename, "index_sha256": sha,
                               "inrelease_sha256": hashlib.sha256(release).hexdigest(), "keyring": key,
                               "keyring_sha256": hashlib.sha256(keys[key]).hexdigest()}
        lock = {"schema_version": 1, "kind": "postgresql-apt-corresponding-source", "indexes": indexes,
                "sources": [self.source], "inventory_sha256": {"linux/amd64": "a" * 64, "linux/arm64": "b" * 64}}
        return lock, metadata

    def controls(self, lock):
        source_lock = self.root / "source-lock.json"
        source_lock.write_text(json.dumps(lock))
        coverage = self.root / "coverage.json"
        coverage.write_text(json.dumps({"schema_version": 1, "source_asset_manifest_id": hashlib.sha256(source_lock.read_bytes()).hexdigest(),
                                       "inventory_sha256": lock["inventory_sha256"],
                                       "sources": [{"package": source["source"], "version": source["version"]} for source in lock["sources"]]}))
        return source_lock, coverage

    def test_bad_signature_or_signed_index_linkage_fails(self):
        lock, metadata = self.metadata_fixture()
        with patch("source_metadata.subprocess.run", return_value=SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(ValueError, "signature"):
                verify_metadata(lock, metadata)
        with patch("source_metadata.subprocess.run", return_value=SimpleNamespace(returncode=0)):
            verify_metadata(lock, metadata)
            # Rehashing the lock's index does not rewrite the signed checksum.
            changed = metadata / "debian-trixie/Sources.xz"
            changed.write_bytes(changed.read_bytes() + b"changed")
            lock["indexes"]["debian-trixie"]["index_sha256"] = hashlib.sha256(changed.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "signed release"):
                verify_metadata(lock, metadata)

    def test_rehashed_wrong_suite_and_wrong_source_row_fail(self):
        lock, metadata = self.metadata_fixture()
        release = metadata / "debian-trixie/InRelease"
        original = release.read_bytes()
        release.write_bytes(original.replace(b"Codename: trixie", b"Codename: other"))
        lock["indexes"]["debian-trixie"]["inrelease_sha256"] = hashlib.sha256(release.read_bytes()).hexdigest()
        with patch("source_metadata.subprocess.run", return_value=SimpleNamespace(returncode=0)):
            with self.assertRaisesRegex(ValueError, "suite"):
                verify_metadata(lock, metadata)
            release.write_bytes(original)
            lock["indexes"]["debian-trixie"]["inrelease_sha256"] = hashlib.sha256(original).hexdigest()
            lock["sources"][0]["version"] = "newer-version"
            with self.assertRaisesRegex(ValueError, "absent"):
                verify_metadata(lock, metadata)

    def test_failed_retry_invalidates_success_and_rejects_empty_coverage(self):
        lock, metadata = self.metadata_fixture()
        lock["sources"] = []
        source_lock, coverage = self.controls(lock)
        output = self.root / "collected"
        output.mkdir()
        (output / "verification.json").write_text(json.dumps({"passed": True}))
        with self.assertRaises(ValueError):
            collect(source_lock=source_lock, coverage=coverage, metadata=metadata, output=output)
        self.assertIs(json.loads((output / "verification.json").read_text())["passed"], False)

    def test_collect_refuses_unrelated_files_and_symlink_parents(self):
        lock, metadata = self.metadata_fixture()
        source_lock, coverage = self.controls(lock)
        output = self.root / "collected"
        output.mkdir()
        unrelated = output / "user-file"
        unrelated.write_bytes(b"preserve")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            collect(source_lock=source_lock, coverage=coverage, metadata=metadata, output=output)
        self.assertEqual(unrelated.read_bytes(), b"preserve")
        alias = self.root / "alias"
        alias.symlink_to(output, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            collect(source_lock=source_lock, coverage=coverage, metadata=metadata, output=alias / "child")

    def public_fixture(self):
        lock, metadata = self.metadata_fixture()
        source_lock, coverage = self.controls(lock)
        manifest = hashlib.sha256(source_lock.read_bytes()).hexdigest()
        url = "https://github.com/PatrikSi/threatlens/releases/download/sources-postgres-16.16-" + manifest[:12] + "/postgres-16.16-apt-sources.zip"
        covered = json.loads(coverage.read_text())
        covered["source_asset_url"] = url
        coverage.write_text(json.dumps(covered))
        archive = self.root / "public.zip"
        report = {"passed": True, "source_manifest_sha256": manifest, "inventory_sha256": lock["inventory_sha256"],
                  "source_packages": 1, "source_files": 2}
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.write(source_lock, "source-lock.json")
            bundle.write(coverage, "coverage.json")
            bundle.writestr("verification.json", json.dumps(report))
            bundle.writestr("README.txt", "synthetic source archive")
            for path in metadata.rglob("*"):
                if path.is_file():
                    bundle.write(path, "metadata/" + str(path.relative_to(metadata)))
            for row in self.source["files"]:
                bundle.write(self.directory / row["file"], "packages/debian-trixie/pool/main/a/acl/" + row["file"])
        artifact = {"url": url, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                    "source_manifest_sha256": manifest, "bytes": archive.stat().st_size}
        return archive, artifact, source_lock, coverage

    def test_local_archive_verification_does_not_claim_public_access(self):
        archive, artifact, source_lock, coverage = self.public_fixture()
        result = verify_archive(archive, artifact, source_lock=source_lock, coverage=coverage)
        self.assertTrue(result["passed"])
        self.assertFalse(result["public_availability_verified"])
        for change in ({"bytes": artifact["bytes"] + 1}, {"sha256": "0" * 64}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_archive(archive, {**artifact, **change}, source_lock=source_lock, coverage=coverage)

    def test_rehashed_public_archive_cannot_change_metadata_or_add_unrelated_data(self):
        archive, artifact, source_lock, coverage = self.public_fixture()
        for extra in (False, True):
            with self.subTest(extra=extra):
                changed = self.root / ("extra.zip" if extra else "metadata.zip")
                with zipfile.ZipFile(archive) as original, zipfile.ZipFile(changed, "w") as replacement:
                    for entry in original.infolist():
                        payload = original.read(entry)
                        if not extra and entry.filename == "metadata/debian-trixie/InRelease":
                            payload += b"changed"
                        replacement.writestr(entry.filename, payload)
                    if extra:
                        replacement.writestr("unrelated-private-data", b"must not be packaged")
                updated = {**artifact, "sha256": hashlib.sha256(changed.read_bytes()).hexdigest(), "bytes": changed.stat().st_size}
                with self.assertRaises(ValueError):
                    verify_archive(changed, updated, source_lock=source_lock, coverage=coverage)

    def test_anonymous_download_does_not_forward_project_credentials(self):
        archive, artifact, source_lock, coverage = self.public_fixture()
        request_headers = []
        def opened(request, timeout):
            request_headers.append(dict(request.header_items()))
            return io.BytesIO(archive.read_bytes())
        with patch("public_source.urllib.request.build_opener", return_value=SimpleNamespace(open=opened)), \
                patch.dict("os.environ", {"GITHUB_TOKEN": "synthetic inactive token"}):
            result = verify_public_source(artifact, source_lock=source_lock, coverage=coverage)
        self.assertTrue(result["public_availability_verified"])
        self.assertFalse(any(key.lower() == "authorization" for key in request_headers[0]))

    def test_public_artifact_and_redirects_refuse_arbitrary_targets(self):
        _, artifact, _, _ = self.public_fixture()
        for url in (artifact["url"] + "?token=bad", artifact["url"].replace("github.com", "github.com.evil.invalid"),
                    artifact["url"].replace("https:", "http:")):
            with self.subTest(url=url):
                self.assertFalse(valid_artifact({**artifact, "url": url}))
        handler = PublicAssetRedirects()
        for url in ("http://release-assets.githubusercontent.com/source", "https://127.0.0.1/source",
                    "https://github.com.evil.invalid/source", "https://user:password@github.com/source"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                handler.redirect_request(None, None, 302, "Found", {}, url)

    def test_exact_descriptor_and_every_archive_are_verified(self):
        self.assertEqual(verify_sources(self.lock, self.root), 2)

    def test_modified_or_missing_archive_fails(self):
        path = self.directory / self.original["file"]
        path.write_bytes(b"newer source is not equivalent")
        with self.assertRaises(ValueError):
            verify_sources(self.lock, self.root)
        path.unlink()
        with self.assertRaises(ValueError):
            verify_sources(self.lock, self.root)

    def test_rehashed_descriptor_cannot_substitute_source_version_or_members(self):
        for changed in (self.descriptor.replace(b"Version: 1-1", b"Version: 2-1"),
                        self.descriptor.replace(b"Source: acl", b"Source: other"),
                        self.descriptor + b" " + b"a" * 64 + b" 1 extra.tar.xz\n"):
            with self.subTest(changed=changed[:35]):
                (self.directory / "acl_1-1.dsc").write_bytes(changed)
                self.source["files"][-1] = row("acl_1-1.dsc", changed)
                with self.assertRaises(ValueError):
                    verify_sources(self.lock, self.root)

    def test_duplicate_subject_and_symlink_are_rejected(self):
        with self.assertRaises(ValueError):
            verify_sources({"sources": [self.source, self.source]}, self.root)
        path = self.directory / self.original["file"]
        target = self.root / "real-source"
        path.rename(target)
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            verify_sources(self.lock, self.root)

    def test_archive_paths_and_descriptors_fail_closed(self):
        for directory in ("../pool/main/a/acl", "pool/main/../../outside", "/pool/main/a/acl"):
            with self.subTest(directory=directory), self.assertRaises(ValueError):
                source_files({**self.source, "directory": directory})
        for name in ("../outside.tar", "/outside.tar", "-option.tar", "a/b.tar", "a?token=bad"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                source_files({**self.source, "files": [{**self.original, "file": name}]})
        with self.assertRaises(ValueError):
            source_files({**self.source, "files": [self.original]})

    def test_metadata_duplicates_and_missing_checksums_fail(self):
        with self.assertRaises(ValueError):
            list(records(["Source: acl", "Source: other"]))
        with self.assertRaises(ValueError):
            checksums("")
        with self.assertRaises(ValueError):
            checksums("a" * 64 + " 1 file\n" + "a" * 64 + " 1 file\n")

    def test_source_redirect_cannot_target_local_or_unapproved_host(self):
        handler = OfficialRedirects()
        for url in ("http://deb.debian.org/unsafe", "https://127.0.0.1/source", "file:///etc/passwd",
                    "https://deb.debian.org.evil.invalid/source", "https://user:password@deb.debian.org/source"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                handler.redirect_request(None, None, 302, "Found", {}, url)

    def test_packaging_refuses_symlinks_and_existing_destination(self):
        (self.root / "unsafe").symlink_to(self.directory)
        with self.assertRaises(ValueError):
            package(self.root, self.root.parent / (self.root.name + ".zip"))
        archive = self.root.parent / (self.root.name + ".zip")
        self.addCleanup(archive.unlink, missing_ok=True)
        archive.touch()
        with self.assertRaises(ValueError):
            package(self.root, archive)


if __name__ == "__main__":
    unittest.main()
