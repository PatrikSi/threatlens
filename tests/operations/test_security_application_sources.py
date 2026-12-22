"""Adversarial source-delivery tests use ordinary offline files, never imported recipes."""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "distribution"))
metadata = importlib.import_module("application_metadata")
sources = importlib.import_module("application_sources")


class AlpineBootstrapTests(unittest.TestCase):
    def test_build_inputs_match_both_platforms_and_corresponding_source_lock(self):
        root = Path(__file__).resolve().parents[2]
        inputs = root / "web/build/alpine"
        lock = json.loads((root / "config/releases/application-web-source-lock.json").read_text())
        recipe, = (row for row in lock["recipes"] if row["origin"] == "apk-tools")
        expected = set()
        for rows in lock["packages"].values():
            for package in rows:
                if package["origin"] == "apk-tools":
                    self.assertEqual(package["commit"], recipe["commit"])
                    expected.add("{architecture}/{package}-{version}.apk".format(**package))
        self.assertEqual(len(expected), 4)
        archive, = inputs.glob("*-source.zip")
        expected.add(archive.name)
        self.assertEqual({str(p.relative_to(inputs)) for p in inputs.glob("*/*.apk")}, expected - {archive.name})
        sums = {f"{metadata.sha256(inputs / name)}  {name}" for name in expected}
        self.assertEqual(set((inputs / "SHA256SUMS").read_text().splitlines()), sums)
        origin = "apk-tools-" + recipe["commit"]
        with zipfile.ZipFile(archive) as source:
            members = set()
            for entry in recipe["files"]:
                path = f"recipes/{origin}/{entry['path']}"
                members.add(path)
                self.assertEqual(hashlib.sha256(source.read(path)).hexdigest(), entry["sha256"])
            for entry in recipe["sources"]:
                folder = "recipes" if entry["kind"] == "recipe" else "sources"
                path = f"{folder}/{origin}/{entry['name']}"
                members.add(path)
                self.assertEqual(hashlib.sha512(source.read(path)).hexdigest(), entry["sha512"])
            self.assertCountEqual(source.namelist(), members)


class ApplicationSourceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "materials"
        self.payload = b"exact upstream source archive\n"
        self.patch_bytes = b"exact local patch\n"
        self.commit = "1" * 40
        self.recipe = ("pkgname=sample\npkgver=1.0\npkgrel=0\n"
                       "source=\"sample-$pkgver.tar.gz::https://github.com/example/sample/archive/v$pkgver.tar.gz\n"
                       "fix.patch\"\nsha512sums=\"\n" + hashlib.sha512(self.payload).hexdigest()
                       + "  sample-1.0.tar.gz\n" + hashlib.sha512(self.patch_bytes).hexdigest() + "  fix.patch\n\"\n").encode()
        self.recipe_files = {"APKBUILD": self.recipe, "fix.patch": self.patch_bytes,
                             "BUILD-NOTES": b"unreferenced recipe build instructions are also retained\n"}
        self.inputs = {"schema_version": 1, "platforms": {}}
        for platform, arch in metadata.PLATFORMS.items():
            key = platform.split("/")[1]
            inventory = self.root / (key + "-installed")
            inventory.write_bytes(self.inventory(arch))
            inspection = self.root / (key + "-image.json")
            inspection.write_text(json.dumps({"Id": "sha256:" + ("a" if key == "amd64" else "b") * 64,
                                              "Os": "linux", "Architecture": key,
                                              "Config": {"Labels": {"org.opencontainers.image.title": "ThreatLens Web",
                                                                    "org.opencontainers.image.version": "2.3.0",
                                                                    "org.opencontainers.image.revision": "c" * 40}}}))
            capture = self.root / (key + "-capture.json")
            self.inputs["platforms"][platform] = {"inventory": str(inventory), "inspection": str(inspection), "capture": str(capture)}
            self.capture_receipt(platform)

    def capture_receipt(self, platform):
        row = self.inputs["platforms"][platform]
        inventory, inspection = Path(row["inventory"]), Path(row["inspection"])
        report = {"schema_version": 1, "passed": True, "cleanup_verified": True, "platform": platform,
                  "expected_version": "2.3.0", "expected_revision": "c" * 40,
                  "components": {"web": {"passed": True, "image_id": json.loads(inspection.read_text())["Id"],
                                         "copied_without_execution": True}}}
        for kind, file, relative in (("inventory", inventory, "web/installed"), ("inspection", inspection, "web/image.json")):
            report["components"]["web"][kind] = {"path": relative, "bytes": file.stat().st_size, "sha256": metadata.sha256(file)}
        Path(row["capture"]).write_text(json.dumps(report))

    def inventory(self, arch):
        return (f"P:sample\nV:1.0-r0\nA:{arch}\nL:GPL-2.0-only\no:sample\nc:{self.commit}\n"
                "U:https://example.invalid\nF:etc\nF:usr\n\n"
                f"P:nginx\nV:1.31.11-r1\nA:{arch}\nL:BSD-2-Clause\no:nginx\n\n"
                f"P:nginx-module-njs\nV:1.31.11.1.0.2-r1\nA:{arch}\nL:2-clause BSD-like license\no:nginx-module-njs\n\n").encode()

    def official(self, url, limit=8_000_000):
        recipe = self.tree([{"path": name, "type": "blob", "mode": "100644",
                             "sha": metadata.git_blob(data), "size": len(data)} for name, data in self.recipe_files.items()])
        main = self.tree([{"path": "sample", "type": "tree", "mode": "040000", "sha": recipe["sha"]}])
        root = self.tree([{"path": "main", "type": "tree", "mode": "040000", "sha": main["sha"]}])
        root["sha"] = self.commit  # GitHub's commit projection echoes the requested commit, not a tree ID.
        docs = {sources.API + self.commit: root, sources.API + main["sha"]: main, sources.API + recipe["sha"]: recipe}
        if url in docs:
            return json.dumps(docs[url]).encode()
        prefix = sources.RAW + self.commit + "/main/sample/"
        if url.startswith(prefix) and url[len(prefix):] in self.recipe_files:
            return self.recipe_files[url[len(prefix):]]
        raise AssertionError("Unexpected official metadata request")

    def tree(self, entries):
        payload = b"".join(row["mode"].lstrip("0").encode() + b" " + row["path"].encode() + b"\0" + bytes.fromhex(row["sha"])
                           for row in sorted(entries, key=lambda row: row["path"] + ("/" if row["type"] == "tree" else "")))
        return {"sha": hashlib.sha1(b"tree " + str(len(payload)).encode() + b"\0" + payload).hexdigest(),
                "truncated": False, "tree": entries}

    def prepare(self):
        with patch.object(sources, "_official_bytes", side_effect=self.official):
            lock = sources.prepare(self.inputs, self.output)
        return lock

    def completed(self):
        lock = self.prepare()
        path = self.output / "sources" / ("sample-" + self.commit) / "sample-1.0.tar.gz"
        path.parent.mkdir(parents=True)
        path.write_bytes(self.payload)
        result = sources.collect(self.output / "application-source-lock.json", self.output, verify_only=True)
        return lock, result

    def save_lock(self, lock):
        sources.atomic_json(self.output / "application-source-lock.json", lock)

    def test_complete_recipe_and_both_actual_inventories_are_retained(self):
        lock, report = self.completed()
        self.assertTrue(report["passed"])
        self.assertFalse(report["legal_clearance"])
        self.assertEqual(report["recipe_directories"], 1)
        self.assertEqual(report["source_members"], 2)
        self.assertEqual(report["copyleft_binary_records"], {platform: 1 for platform in metadata.PLATFORMS})
        self.assertEqual(len(lock["recipes"][0]["files"]), 3)
        self.assertFalse(lock["packages"]["linux/amd64"][0]["requires_source"])  # nginx separate BSD route.
        self.assertEqual(sources.verify(lock, self.output), report)

    def test_checksum_substitution_and_missing_source_invalidate_success(self):
        for corruption in ("replace", "remove"):
            with self.subTest(corruption=corruption):
                if self.output.exists():
                    shutil.rmtree(self.output)
                self.completed()
                path = self.output / "sources" / ("sample-" + self.commit) / "sample-1.0.tar.gz"
                if corruption == "replace":
                    path.write_bytes(b"foreign source")
                else:
                    path.unlink()
                with self.assertRaises((ValueError, OSError)):
                    sources.collect(self.output / "application-source-lock.json", self.output, verify_only=True)
                self.assertFalse(json.loads((self.output / "application-source-verification.json").read_text())["passed"])

    def test_recipe_omission_cannot_be_hidden_by_removing_lock_entry(self):
        lock, _ = self.completed()
        row = next(row for row in lock["recipes"][0]["files"] if row["path"] == "BUILD-NOTES")
        lock["recipes"][0]["files"].remove(row)
        (self.output / "recipes" / ("sample-" + self.commit) / "BUILD-NOTES").unlink()
        self.save_lock(lock)
        with self.assertRaisesRegex(ValueError, "complete official recipe directory"):
            sources.collect(self.output / "application-source-lock.json", self.output, verify_only=True)

    def test_platform_and_image_identity_cannot_be_changed_in_lock_only(self):
        lock, _ = self.completed()
        for field, value in (("image_id", "sha256:" + "f" * 64), ("version", "9.9.9"), ("source_revision", "e" * 40)):
            with self.subTest(field=field):
                changed = copy.deepcopy(lock)
                changed["platforms"]["linux/arm64"][field] = value
                self.save_lock(changed)
                with self.assertRaisesRegex(ValueError, "observed inspection"):
                    sources.collect(self.output / "application-source-lock.json", self.output, verify_only=True)

    def test_wrong_observed_architecture_is_rejected_before_source_fetch(self):
        arm = Path(self.inputs["platforms"]["linux/arm64"]["inspection"])
        row = json.loads(arm.read_text())
        row["Architecture"] = "amd64"
        arm.write_text(json.dumps(row))
        with patch.object(sources, "_official_bytes") as fetch, self.assertRaises(ValueError):
            sources.prepare(self.inputs, self.output)
        fetch.assert_not_called()

    def test_both_platform_inventories_and_complete_source_union_are_required(self):
        with self.assertRaises(ValueError):
            metadata.source_groups({"linux/amd64": metadata.apk_inventory(self.inventory("x86_64"), "linux/amd64")})
        lock, _ = self.completed()
        lock["recipes"] = []
        self.save_lock(lock)
        with self.assertRaisesRegex(ValueError, "Every and only installed"):
            sources.collect(self.output / "application-source-lock.json", self.output, verify_only=True)

    def test_malicious_paths_and_origins_fail_before_downloading(self):
        lock = self.prepare()
        for origin in ("../outside", "/tmp/outside"):
            changed = copy.deepcopy(lock)
            changed["recipes"][0]["origin"] = origin
            self.save_lock(changed)
            with patch.object(sources, "retrieve") as fetch, self.assertRaises(ValueError):
                sources.collect(self.output / "application-source-lock.json", self.output)
            fetch.assert_not_called()
        for path in ("../file", "/etc/passwd", "dir/../file", "dir\\file", "C:/outside", "file\nname"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                metadata.relative_path(path)

    def test_source_url_credentials_private_origins_and_redirects_are_rejected(self):
        for url in ("http://gcc.gnu.org/source", "https://127.0.0.1/source", "https://github.com@127.0.0.1/source",
                    "https://user:password@github.com/source", "https://github.com:444/source"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                metadata.source_url(url)
        with self.assertRaises(ValueError):
            sources.SourceRedirects().redirect_request(None, None, 302, "", {}, "https://127.0.0.1/internal")

    def test_imported_recipe_execution_and_ambiguous_source_mutation_are_rejected(self):
        for expression in ('source="$(touch /tmp/never)"', 'source="`uname`"', 'source="${pkgver:-fallback}"',
                           'source="https://github.com/example/a"\nsource+=" https://github.com/example/b"'):
            text = self.recipe.decode()
            start = text.index("source=")
            end = text.index("sha512sums=")
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                metadata.recipe_sources((text[:start] + expression + "\n" + text[end:]).encode())
        for prefix, suffix in (("if true; then\n", "fi\n"), ("build() {\n", "}\n")):
            text = self.recipe.decode()
            start, end = text.index("source="), text.index("sha512sums=")
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                metadata.recipe_sources((text[:start] + prefix + text[start:end] + suffix + text[end:]).encode())
        with self.assertRaises(ValueError):
            metadata.recipe_sources(self.recipe.replace(b'source="sample-', b"source='sample-").replace(
                b'fix.patch"', b"fix.patch'"))

    def test_checksum_skip_duplicate_and_unlisted_source_are_rejected(self):
        for value in (self.recipe.replace(hashlib.sha512(self.payload).hexdigest().encode(), b"SKIP"),
                      self.recipe.replace(b"fix.patch\n\"", b"extra.patch\n\""),
                      self.recipe.replace(b"fix.patch\n\"", b"fix.patch\n" + hashlib.sha512(self.patch_bytes).hexdigest().encode() + b"  fix.patch\n\"")):
            with self.subTest(value=value[-100:]), self.assertRaises(ValueError):
                metadata.recipe_sources(value)

    def test_source_metadata_expansion_has_bounded_bytes_depth_and_work(self):
        for value in (b"x" * 256_001,
                      b"pkgver=1\npkgrel=0\nsource=\"" + b"x" * 64_001 + b"\"\nsha512sums=\"\"\n",
                      b"value=x\nsource=\"" + b"$value " * 257 + b"\"\nsha512sums=\"\"\n",
                      b"value=$value\nsource=\"$value\"\nsha512sums=\"\"\n",
                      b"value=x\nsource=\"${value%%*}\"\nsha512sums=\"\"\n"):
            with self.subTest(bytes=len(value)), self.assertRaises(ValueError):
                metadata.recipe_sources(value)

    def test_recipe_symlink_and_incomplete_tree_are_rejected(self):
        for entry in ({"path": "APKBUILD", "mode": "120000", "type": "blob", "sha": "a" * 40, "size": 1},
                      {"path": "../APKBUILD", "mode": "100644", "type": "blob", "sha": "a" * 40, "size": 1}):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                metadata.tree_entries({"truncated": False, "tree": [entry]})
        with self.assertRaises(ValueError):
            metadata.tree_entries({"truncated": True, "tree": []})

    def test_unrecorded_symlinks_nonregular_payload_and_extra_files_are_rejected(self):
        lock, _ = self.completed()
        dangling = self.output / "unrecorded-link"
        dangling.symlink_to(self.root / "absent")
        with self.assertRaises(ValueError):
            sources.verify(lock, self.output)
        dangling.unlink()
        fifo = self.output / "pipe"
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            sources.verify(lock, self.output)
        fifo.unlink()
        extra = self.output / "unrelated"
        extra.write_text("unrelated")
        with self.assertRaises(ValueError):
            sources.verify(lock, self.output)

    def test_package_reverifies_bytes_and_is_deterministic_without_overwrite(self):
        self.completed()
        first, second = self.root / "first.zip", self.root / "second.zip"
        sources.package(self.output, first)
        sources.package(self.output, second)
        self.assertEqual(metadata.sha256(first), metadata.sha256(second))
        with zipfile.ZipFile(first) as archive:
            self.assertTrue(any(name.endswith("BUILD-NOTES") for name in archive.namelist()))
            self.assertTrue(all(not name.startswith("/") and ".." not in Path(name).parts for name in archive.namelist()))
        with self.assertRaises(ValueError):
            sources.package(self.output, first)
        (self.output / "recipes" / ("sample-" + self.commit) / "fix.patch").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            sources.package(self.output, self.root / "third.zip")

    def test_retained_image_metadata_does_not_export_environment_or_unrelated_labels(self):
        path = Path(self.inputs["platforms"]["linux/amd64"]["inspection"])
        document = json.loads(path.read_text())
        document["Config"]["Env"] = ["PRIVATE_VALUE=must-not-be-published"]
        document["Config"]["Labels"]["private-value"] = "must-not-be-published"
        path.write_text(json.dumps(document))
        self.capture_receipt("linux/amd64")
        self.prepare()
        retained = (self.output / "inventories/linux-amd64/image.json").read_text()
        self.assertNotIn("must-not-be-published", retained)
        self.assertNotIn("Env", retained)

    def test_inventory_must_match_same_successful_owned_capture_and_cleanup(self):
        path = Path(self.inputs["platforms"]["linux/amd64"]["capture"])
        report = json.loads(path.read_text())
        for change in ({"passed": False}, {"cleanup_verified": False}, {"platform": "linux/arm64"}):
            with self.subTest(change=change):
                path.write_text(json.dumps({**report, **change}))
                if self.output.exists():
                    shutil.rmtree(self.output)
                with patch.object(sources, "_official_bytes") as fetch, self.assertRaises(ValueError):
                    sources.prepare(self.inputs, self.output)
                fetch.assert_not_called()
        path.write_text(json.dumps(report))
        inventory = Path(self.inputs["platforms"]["linux/amd64"]["inventory"])
        inventory.write_bytes(inventory.read_bytes() + b"\n")
        shutil.rmtree(self.output)
        with patch.object(sources, "_official_bytes") as fetch, self.assertRaises(ValueError):
            sources.prepare(self.inputs, self.output)
        fetch.assert_not_called()

    def test_git_link_text_is_inert_and_must_bind_a_retained_ordinary_recipe_file(self):
        self.recipe_files["post-install"] = b"post-upgrade"
        self.recipe_files["post-upgrade"] = b"#!/bin/sh\nexit 0\n"
        original_tree = self.tree

        def link_tree(entries):
            for entry in entries:
                if entry["path"] == "post-install":
                    entry["mode"] = "120000"
            return original_tree(entries)

        with patch.object(self, "tree", side_effect=link_tree), patch.object(sources, "_official_bytes", side_effect=self.official):
            lock = sources.prepare(self.inputs, self.output)
        link = self.output / "recipes" / ("sample-" + self.commit) / "post-install"
        self.assertFalse(link.is_symlink())
        self.assertEqual(link.read_bytes(), b"post-upgrade")
        self.assertEqual(next(row for row in lock["recipes"][0]["files"] if row["path"] == "post-install")["mode"], "120000")
        for value in (b"../outside", b"/etc/passwd", b"missing"):
            with self.subTest(value=value):
                link.write_bytes(value)
                with self.assertRaises(ValueError):
                    sources._validate_link_blobs(link.parent, lock["recipes"][0]["files"])

    def test_git_tree_omission_cannot_keep_its_official_object_identity(self):
        tree = self.tree([{"path": "APKBUILD", "mode": "100644", "type": "blob", "sha": "a" * 40, "size": 1},
                          {"path": "patch", "mode": "100644", "type": "blob", "sha": "b" * 40, "size": 1}])
        metadata.verify_git_tree(tree)
        tree["tree"].pop()
        with self.assertRaisesRegex(ValueError, "object identity"):
            metadata.verify_git_tree(tree)

    def artifact(self, archive):
        lock = self.output / "application-source-lock.json"
        return {"url": sources.artifact_url(metadata.sha256(lock)), "sha256": metadata.sha256(archive),
                "bytes": archive.stat().st_size, "source_manifest_sha256": metadata.sha256(lock)}

    def test_public_archive_verifier_rechecks_exact_lock_members_receipt_and_source_bytes(self):
        self.completed()
        archive = self.root / "source.zip"
        sources.package(self.output, archive)
        result = sources.verify_archive(archive, lock=self.output / "application-source-lock.json", artifact=self.artifact(archive))
        self.assertTrue(result["passed"])
        self.assertTrue(result["coverage_complete"])
        self.assertFalse(result["legal_clearance"])
        self.assertEqual(result["coverage"]["source_members"], 2)
        self.assertNotIn("anonymous_access_verified", result)

    def test_public_artifact_outer_identity_must_match_before_unpacking(self):
        self.completed()
        archive = self.root / "source.zip"
        sources.package(self.output, archive)
        original = self.artifact(archive)
        for field, value in (("url", "https://example.invalid/source.zip"), ("sha256", "0" * 64),
                             ("bytes", True), ("bytes", archive.stat().st_size + 1), ("source_manifest_sha256", "f" * 64)):
            changed = {**original, field: value}
            with self.subTest(field=field), patch.object(sources, "_unpack") as unpack, self.assertRaises(ValueError):
                sources.verify_archive(archive, lock=self.output / "application-source-lock.json", artifact=changed)
            unpack.assert_not_called()

    def altered_archive(self, original, target, *, omit=None, replace=None, extra=None):
        replace = replace or {}
        with zipfile.ZipFile(original) as incoming, zipfile.ZipFile(target, "w") as outgoing:
            for entry in incoming.infolist():
                if entry.filename != omit:
                    outgoing.writestr(entry, replace.get(entry.filename, incoming.read(entry)))
            if extra is not None:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    outgoing.writestr(*extra)

    def test_rehashed_archives_cannot_hide_missing_or_corrupted_materials_or_stale_receipt(self):
        self.completed()
        original = self.root / "source.zip"
        sources.package(self.output, original)
        member = "sources/sample-" + self.commit + "/sample-1.0.tar.gz"
        changes = [{"omit": member}, {"replace": {member: b"foreign source"}},
                   {"replace": {"README.txt": b"unrelated directions"}},
                   {"replace": {"application-source-lock.json": b"{}"}},
                   {"replace": {"application-source-verification.json": b'{"passed":true}'}}]
        for index, change in enumerate(changes):
            archive = self.root / f"altered-{index}.zip"
            self.altered_archive(original, archive, **change)
            with self.subTest(change=change), self.assertRaises((ValueError, OSError)):
                sources.verify_archive(archive, lock=self.output / "application-source-lock.json", artifact=self.artifact(archive))

    def test_rehashed_archives_reject_paths_links_duplicates_compression_and_extra_members(self):
        self.completed()
        original = self.root / "source.zip"
        sources.package(self.output, original)
        cases = []
        for name, mode, compression in (("../outside", 0o100644, zipfile.ZIP_STORED),
                                        ("unexpected", 0o120777, zipfile.ZIP_STORED),
                                        ("README.txt", 0o100644, zipfile.ZIP_STORED),
                                        ("unexpected", 0o100644, zipfile.ZIP_DEFLATED),
                                        ("unexpected", 0o100644, zipfile.ZIP_STORED)):
            row = zipfile.ZipInfo(name)
            row.external_attr = mode << 16
            row.compress_type = compression
            cases.append(row)
        for index, row in enumerate(cases):
            archive = self.root / f"unsafe-{index}.zip"
            self.altered_archive(original, archive, extra=(row, b"unrelated"))
            with self.subTest(name=row.filename, mode=row.external_attr), self.assertRaises(ValueError):
                sources.verify_archive(archive, lock=self.output / "application-source-lock.json", artifact=self.artifact(archive))
        self.assertFalse((self.root / "outside").exists())

    def control_directory(self):
        output = self.root / "compliance"
        (output / "licenses").mkdir(parents=True)
        repository = Path(__file__).resolve().parents[2]
        for name in sources.LICENSES:
            shutil.copyfile(repository / "web/compliance/licenses" / name, output / "licenses" / name)
        shutil.copyfile(repository / "web/compliance/SOURCE-ACCESS.md", output / "SOURCE-ACCESS.md")
        return output

    def test_tiny_shipped_controls_bind_actual_packages_artifact_licenses_and_separate_notices(self):
        self.completed()
        archive = self.root / "source.zip"
        sources.package(self.output, archive)
        output = self.control_directory()
        access = sources.write_web_controls(archive, lock=self.output / "application-source-lock.json",
                                            artifact=self.artifact(archive), output=output)
        self.assertEqual(access["artifact"], self.artifact(archive))
        self.assertNotIn("public_access_verified", access)
        self.assertFalse(access["legal_clearance"])
        coverage = json.loads((output / "source-coverage.json").read_text())
        self.assertEqual(set(coverage["platforms"]), set(metadata.PLATFORMS))
        self.assertEqual(len((output / "source-coverage.tsv").read_text().splitlines()), 2)
        self.assertEqual(len(coverage["separate_nginx_notices"]), 4)
        self.assertEqual({row["package"] for row in coverage["separate_nginx_notices"]}, {"nginx", "nginx-module-njs"})
        self.assertTrue(all(not row["aports_source_coverage_claimed"] for row in coverage["separate_nginx_notices"]))
        for line in (output / "source-materials.sha256").read_text().splitlines():
            checksum, path = line.split("  ", 1)
            self.assertEqual(metadata.sha256(output / path), checksum)
        self.assertIn("GPL-2.0.txt", (output / "source-materials.sha256").read_text())

    def test_full_license_mirror_corruption_cannot_create_shipped_controls(self):
        self.completed()
        archive = self.root / "source.zip"
        sources.package(self.output, archive)
        output = self.control_directory()
        (output / "licenses/GPL-2.0.txt").write_text("")
        with self.assertRaisesRegex(ValueError, "full copyleft license mirror"):
            sources.write_web_controls(archive, lock=self.output / "application-source-lock.json",
                                        artifact=self.artifact(archive), output=output)
        self.assertFalse((output / "source-access.json").exists())

    def test_build_verifier_accepts_both_platforms_and_rejects_inventory_license_or_notice_drift(self):
        self.completed()
        archive = self.root / "source.zip"
        sources.package(self.output, archive)
        output = self.control_directory()
        sources.write_web_controls(archive, lock=self.output / "application-source-lock.json", artifact=self.artifact(archive), output=output)
        notice = output / "frontend-os-package-legal/nginx/licenses/COPYRIGHT"
        notice.parent.mkdir(parents=True)
        notice.write_text("retained vendor notice fixture\n")
        module_notice = output / "frontend-os-package-legal/nginx-module-njs/licenses/COPYRIGHT"
        module_notice.parent.mkdir(parents=True)
        module_notice.write_text("retained separate njs notice fixture\n")
        binary = self.root / "bin"
        binary.mkdir()
        (binary / "apk").write_text('#!/bin/sh\nprintf "%s\\n" "$APK_TEST_ARCH"\n')
        (binary / "apk").chmod(0o700)
        repository = Path(__file__).resolve().parents[2]
        original = (repository / "web/compliance/verify_source_coverage.sh").read_text()

        def verify(platform):
            script = self.root / "verify-fixture.sh"
            path = self.inputs["platforms"][platform]["inventory"]
            script.write_text(original.replace("/lib/apk/db/installed", shlex.quote(path)))
            return subprocess.run(["sh", str(script), str(output)], capture_output=True, timeout=10,
                                  env={"PATH": str(binary) + os.pathsep + os.environ["PATH"],
                                       "APK_TEST_ARCH": metadata.PLATFORMS[platform], "LC_ALL": "C"}).returncode

        for platform in metadata.PLATFORMS:
            self.assertEqual(verify(platform), 0)
        inventory = Path(self.inputs["platforms"]["linux/amd64"]["inventory"])
        original_inventory = inventory.read_bytes()
        inventory.write_bytes(original_inventory.replace(b"V:1.0-r0", b"V:9.9-r0"))
        self.assertNotEqual(verify("linux/amd64"), 0)
        inventory.write_bytes(original_inventory)
        license_file = output / "licenses/GPL-2.0.txt"
        license_bytes = license_file.read_bytes()
        license_file.write_text("")
        self.assertNotEqual(verify("linux/amd64"), 0)
        license_file.write_bytes(license_bytes)
        notice.unlink()
        self.assertNotEqual(verify("linux/amd64"), 0)

    def test_web_build_ships_and_checks_all_source_controls_before_its_final_user(self):
        repository = Path(__file__).resolve().parents[2]
        dockerfile = (repository / "docker/web.Dockerfile").read_text()
        required = ("SOURCE-ACCESS.md", "source-access.json", "source-coverage.json", "source-coverage.tsv",
                    "source-inventories.tsv", "source-notice-paths.txt", "source-materials.sha256")
        for name in required:
            self.assertIn("compliance/" + name, dockerfile)
        check = "RUN /bin/sh /tmp/verify_source_coverage.sh /usr/share/doc/threatlens"
        self.assertIn(check, dockerfile)
        self.assertLess(dockerfile.index("compliance/source-materials.sha256"), dockerfile.index(check))
        self.assertLess(dockerfile.index(check), dockerfile.rindex("USER nginx"))

    def test_namespace_api_import_does_not_depend_on_the_cli_module_search_path(self):
        scripts = Path(__file__).resolve().parents[2] / "scripts"
        program = ("import sys; sys.path.insert(0, " + repr(str(scripts)) + "); "
                   "from distribution.application_sources import verify_archive; "
                   "assert callable(verify_archive); "
                   "assert not any(path.endswith('/distribution') for path in sys.path)")
        result = subprocess.run([sys.executable, "-I", "-c", program], cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode())


if __name__ == "__main__":
    unittest.main()
