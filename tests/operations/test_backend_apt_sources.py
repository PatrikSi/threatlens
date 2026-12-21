"""Backend supplements cannot substitute PG identity or partial coverage."""
from __future__ import annotations

import copy
import gzip
import hashlib
import importlib
import importlib.util
import io
import json
import lzma
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/distribution"))
module = importlib.import_module("backend_sources")
source_metadata = importlib.import_module("source_metadata")
guard_spec = importlib.util.spec_from_file_location("backend_source_guard", ROOT / "backend/scripts/verify_backend_source_coverage.py")
guard = importlib.util.module_from_spec(guard_spec)
guard_spec.loader.exec_module(guard)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class BackendAPTSourcesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.metadata = self.root / "metadata"
        self.metadata.mkdir()
        sources = []
        for name in ("shared", "extra"):
            data = (name + "-source-never-executed").encode()
            original = {"file": name + "_1.orig.tar.xz", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            descriptor = ("Source: " + name + "\nVersion: 1-1\nChecksums-Sha256:\n "
                          + original["sha256"] + " " + str(len(data)) + " " + original["file"] + "\n").encode()
            files = [original, {"file": name + "_1-1.dsc", "size": len(descriptor), "sha256": hashlib.sha256(descriptor).hexdigest()}]
            source = {"source": name, "version": "1-1", "origin": "debian-trixie", "directory": "pool/main/" + name, "files": files}
            target = self.root / "seed" / source["directory"]
            target.mkdir(parents=True)
            (target / original["file"]).write_bytes(data)
            (target / files[1]["file"]).write_bytes(descriptor)
            sources.append(source)
        text = ""
        for row in sources:
            text += "Package: " + row["source"] + "\nVersion: 1-1\nDirectory: " + row["directory"] + "\nChecksums-Sha256:\n"
            text += "".join(f" {item['sha256']} {item['size']} {item['file']}\n" for item in row["files"]) + "\n"
        indexes = {}
        for key in ("debian-archive-keyring.gpg", "postgres.gpg"):
            (self.metadata / key).write_bytes(b"synthetic-keyring")
        for origin, (base, suite, index) in source_metadata.ORIGINS.items():
            directory = self.metadata / origin
            directory.mkdir()
            compressed = gzip.compress(text.encode()) if index.endswith(".gz") else lzma.compress(text.encode())
            (directory / index).write_bytes(compressed)
            release = "Codename: " + suite + "\nSHA256:\n " + hashlib.sha256(compressed).hexdigest() + " " + str(len(compressed)) + " main/source/" + index + "\n"
            (directory / "InRelease").write_text(release)
            key = "postgres.gpg" if origin == "pgdg" else "debian-archive-keyring.gpg"
            indexes[origin] = {"base_url": base, "suite": suite, "index": index, "index_sha256": sha(directory / index),
                               "inrelease_sha256": sha(directory / "InRelease"), "keyring": key, "keyring_sha256": sha(self.metadata / key)}
        self.pg = self.root / "pg.json"
        pg = {"schema_version": 1, "kind": "postgresql-apt-corresponding-source", "sources": [sources[0]],
              "indexes": indexes, "inventory_sha256": {"linux/amd64": "a" * 64, "linux/arm64": "b" * 64}}
        self.pg.write_text(json.dumps(pg))
        pg_url = "https://github.com/PatrikSi/threatlens/releases/download/sources-postgres-16.16-" + sha(self.pg)[:12] + "/postgres-16.16-apt-sources.zip"
        self.pg_coverage = self.root / "pg-coverage.json"
        self.pg_coverage.write_text(json.dumps({"schema_version": 1, "source_asset_manifest_id": sha(self.pg), "source_asset_url": pg_url,
            "inventory_sha256": pg["inventory_sha256"], "sources": [{"package": "shared", "version": "1-1"}]}))
        self.pg_artifact = self.root / "pg-artifact.json"
        artifact = {"url": pg_url, "sha256": "d" * 64, "bytes": 100, "source_manifest_sha256": sha(self.pg)}
        self.pg_artifact.write_text(json.dumps(artifact))
        self.inventories = {}
        for architecture in ("amd64", "arm64"):
            path = self.root / (architecture + ".tsv")
            path.write_text(f"shared-bin\t1-1\t{architecture}\tshared\t1-1\nextra-bin\t1-1\t{architecture}\textra\t1-1\n")
            self.inventories["linux/" + architecture] = path
        self.lock = self.root / "backend.json"
        self.lock.write_text(json.dumps({"schema_version": 1, "kind": module.KIND, "indexes": indexes,
            "sources": [sources[1]], "shared_sources": [{"source": "shared", "version": "1-1"}],
            "shared_pg_source_manifest_sha256": sha(self.pg), "shared_pg_artifact": artifact,
            "inventory_sha256": {platform: sha(path) for platform, path in self.inventories.items()}}))
        self.coverage = self.root / "coverage.json"
        self.update_coverage()
        self.output = self.root / "output"
        self.signature = patch.object(source_metadata.subprocess, "run", return_value=SimpleNamespace(returncode=0))
        self.signature.start()
        self.addCleanup(self.signature.stop)
        transfer = patch.object(module, "retrieve", side_effect=self.transfer)
        transfer.start()
        self.addCleanup(transfer.stop)

    def update_coverage(self):
        lock = json.loads(self.lock.read_text())
        self.coverage.write_text(json.dumps({"schema_version": 1, "kind": module.KIND,
            "coverage_complete": set(lock["inventory_sha256"]) == module.PLATFORMS,
            "source_asset_manifest_id": sha(self.lock), "source_asset_url": module.asset_url(sha(self.lock)),
            "inventory_sha256": lock["inventory_sha256"],
            "sources": [{"package": row["source"], "version": row["version"]} for row in lock["shared_sources"] + lock["sources"]]}))

    def transfer(self, _url, target, _expected):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.root / "seed" / Path(*target.parts[-4:]), target)

    def collect(self, **options):
        return module.collect(source_lock=self.lock, coverage=self.coverage, shared_source_lock=self.pg,
            shared_coverage=self.pg_coverage, shared_artifact=self.pg_artifact, inventories=self.inventories,
            metadata=self.metadata, output=self.output, **options)

    def test_complete_source_package_and_archive_are_reverified(self):
        report = self.collect()
        self.assertTrue(report["passed"])
        self.assertFalse(report["publishable"])
        archive = self.root / "backend.zip"
        artifact = module.package(self.output, archive)
        checked = module.verify_archive(archive, artifact=artifact, lock=self.lock, coverage=self.coverage)
        self.assertTrue(checked["coverage_complete"])
        self.assertEqual(checked["supplemental_source_files"], 2)
        self.assertTrue(module.valid_artifact(artifact))
        with zipfile.ZipFile(archive) as zipped:
            self.assertFalse(any("packages/" in name and "shared" in name for name in zipped.namelist()))

    def test_partial_preparation_never_passes_or_packages(self):
        lock = json.loads(self.lock.read_text())
        del lock["inventory_sha256"]["linux/arm64"]
        self.lock.write_text(json.dumps(lock))
        self.inventories.pop("linux/arm64")
        self.update_coverage()
        with self.assertRaises(ValueError):
            self.collect()
        report = self.collect(allow_partial=True)
        for key in ("passed", "coverage_complete", "publishable"):
            self.assertFalse(report[key])
        self.assertTrue(report["source_bytes_verified"])
        with self.assertRaises(ValueError):
            module.package(self.output, self.root / "partial.zip")
        covered = json.loads(self.coverage.read_text())
        covered["coverage_complete"] = True
        self.coverage.write_text(json.dumps(covered))
        with self.assertRaises(ValueError):
            self.collect(allow_partial=True)

    def test_wrong_kind_shared_identity_overlap_and_index_substitution_fail(self):
        original = json.loads(self.lock.read_text())
        for mutate in (lambda row: row.update(kind="postgresql-apt-corresponding-source"),
                       lambda row: row.update(shared_pg_source_manifest_sha256="f" * 64),
                       lambda row: row["shared_pg_artifact"].update(sha256="f" * 64),
                       lambda row: row.update(shared_sources=[{"source": "extra", "version": "1-1"}]),
                       lambda row: row["indexes"]["debian-trixie"].update(index_sha256="f" * 64),
                       lambda row: row["sources"][0].update(version="2-1")):
            value = copy.deepcopy(original)
            mutate(value)
            self.lock.write_text(json.dumps(value))
            self.update_coverage()
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.collect()

    def test_failed_retry_invalidates_success_and_rejects_unrelated_or_unsafe_files(self):
        self.collect()
        self.lock.write_text("malformed")
        with self.assertRaises(ValueError):
            self.collect()
        self.assertFalse(json.loads((self.output / "verification.json").read_text())["passed"])
        link = self.root / "alias"
        link.symlink_to(self.output, target_is_directory=True)
        with self.assertRaises(ValueError):
            module.safe_tree(link / "child")
        fifo = self.output / "pipe"
        import os
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            module.safe_tree(self.output)

    def test_inventory_hash_architecture_and_complete_source_union_fail_closed(self):
        path = self.inventories["linux/arm64"]
        path.write_text(path.read_text().replace("arm64", "amd64"))
        with self.assertRaises(ValueError):
            self.collect()
        lock = json.loads(self.lock.read_text())
        lock["inventory_sha256"]["linux/arm64"] = sha(path)
        self.lock.write_text(json.dumps(lock))
        self.update_coverage()
        with self.assertRaises(ValueError):
            self.collect()
        path.write_text("unknown-bin\t1\tarm64\tuncovered\t1\n")
        lock["inventory_sha256"]["linux/arm64"] = sha(path)
        self.lock.write_text(json.dumps(lock))
        self.update_coverage()
        with self.assertRaises(ValueError):
            self.collect()

    def test_descriptor_member_tampering_and_stale_receipt_cannot_package(self):
        self.collect()
        descriptor = next(self.output.rglob("*.dsc"))
        descriptor.write_bytes(descriptor.read_bytes() + b"changed")
        with self.assertRaises(ValueError):
            module.package(self.output, self.root / "changed.zip")
        unrelated = self.output / "unexpected"
        unrelated.write_bytes(b"preserve")
        with self.assertRaises(ValueError):
            module.package(self.output, self.root / "extra.zip")
        self.assertEqual(unrelated.read_bytes(), b"preserve")

    def test_unrelated_duplicate_symlink_and_pg_public_artifact_are_rejected(self):
        self.collect()
        archive = self.root / "backend.zip"
        artifact = module.package(self.output, archive)
        self.assertFalse(module.valid_artifact(json.loads(self.pg_artifact.read_text())))
        for case in ("unrelated", "duplicate", "symlink"):
            target = self.root / (case + ".zip")
            with zipfile.ZipFile(archive) as source, zipfile.ZipFile(target, "w") as output:
                for info in source.infolist():
                    if case == "symlink" and info.filename == "README.txt":
                        info.external_attr = 0o120777 << 16
                    output.writestr(info, source.read(info.filename))
                if case != "symlink":
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", UserWarning)
                        output.writestr("README.txt" if case == "duplicate" else "unrelated", b"extra")
            changed = {**artifact, "sha256": sha(target), "bytes": target.stat().st_size}
            with self.subTest(case=case), self.assertRaises(ValueError):
                module.verify_archive(target, changed, lock=self.lock, coverage=self.coverage)

    def test_public_download_uses_no_credentials_and_still_requires_shared_pg_check(self):
        self.collect()
        archive = self.root / "backend.zip"
        artifact = module.package(self.output, archive)
        captured = []

        def opened(request, timeout):
            captured.append(request)
            return io.BytesIO(archive.read_bytes())

        with patch.object(module.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = opened
            report = module.verify_public_source(artifact, source_lock=self.lock, coverage=self.coverage)
        self.assertTrue(report["public_availability_verified"])
        self.assertFalse(report["shared_public_availability_verified"])
        self.assertFalse(report["publishable"])
        self.assertNotIn("Authorization", captured[0].headers)
        self.assertEqual(captured[0].full_url, artifact["url"])

    def test_baked_runtime_guard_binds_actual_inventory_and_source_access(self):
        self.collect()
        artifact = module.package(self.output, self.root / "backend.zip")
        compliance = self.root / "compliance"
        compliance.mkdir()
        shutil.copyfile(self.lock, compliance / "backend-apt-source-packages.json")
        shutil.copyfile(self.coverage, compliance / "backend-apt-source-coverage.json")
        access = {"schema_version": 1, "kind": module.KIND, "source_manifest_sha256": sha(self.lock),
                  "source_artifact": artifact, "shared_pg_artifact": json.loads(self.pg_artifact.read_text())}
        target = compliance / "backend-apt-source-access.json"
        target.write_text(json.dumps(access))
        raw = self.inventories["linux/amd64"].read_bytes()
        report = guard.verify_inventory(raw, platform="linux/amd64", compliance=compliance)
        self.assertTrue(report["passed"])
        self.assertEqual(report["binary_packages"], 2)
        for inventory, platform in ((raw + b"drift", "linux/amd64"), (raw, "linux/arm64"), (raw, "linux/unknown")):
            with self.subTest(platform=platform), self.assertRaises(ValueError):
                guard.verify_inventory(inventory, platform=platform, compliance=compliance)
        access["source_artifact"]["sha256"] = "missing"
        target.write_text(json.dumps(access))
        with self.assertRaises(ValueError):
            guard.verify_inventory(raw, platform="linux/amd64", compliance=compliance)

    def test_baked_canonical_controls_match_release_controls_and_recipe(self):
        for suffix in ("packages", "coverage", "access"):
            self.assertEqual((ROOT / f"backend/compliance/backend-apt-source-{suffix}.json").read_bytes(),
                             (ROOT / f"config/releases/backend-apt-source-{suffix}.json").read_bytes())
        self.assertEqual((ROOT / "docker/backend.Dockerfile").read_bytes(),
                         (ROOT / "backend/compliance/recipes/backend.Dockerfile").read_bytes())


if __name__ == "__main__":
    unittest.main()
