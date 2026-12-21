"""Reject unsafe, changed or incomplete exported provenance materials."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("infrastructure_artifacts", ROOT / "scripts/verify_infrastructure_artifacts.py")
ARTIFACTS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ARTIFACTS)


class InfrastructureArtifactVerifierTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="threatlens-artifact-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.member = self.root / "notice.txt"
        self.member.write_text("Synthetic notice material.\n")
        self.checksum = hashlib.sha256(self.member.read_bytes()).hexdigest()
        self.manifest = self.root / "files.sha256"
        self.manifest.write_text(self.checksum + "  ./notice.txt\n")

    def test_complete_manifest_verifies_and_changed_member_fails(self):
        self.assertEqual(ARTIFACTS._verify_file_manifest(self.root), 1)
        self.member.write_text("Changed notice.\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            ARTIFACTS._verify_file_manifest(self.root)

    def test_unrecorded_file_and_nested_manifest_payload_fail(self):
        (self.root / "extra.txt").write_text("Unrecorded material")
        with self.assertRaisesRegex(ValueError, "every file"):
            ARTIFACTS._verify_file_manifest(self.root)
        (self.root / "extra.txt").unlink()
        (self.root / "nested").mkdir()
        (self.root / "nested/files.sha256").write_text("Nested files need ordinary integrity coverage.")
        with self.assertRaisesRegex(ValueError, "every file"):
            ARTIFACTS._verify_file_manifest(self.root)

    def test_path_escape_symlink_and_duplicate_manifest_members_fail(self):
        for relative in ("../notice.txt", str(self.member.resolve()), "./alias.txt"):
            with self.subTest(relative=relative):
                alias = self.root / "alias.txt"
                if relative == "./alias.txt":
                    alias.symlink_to(self.member)
                self.manifest.write_text(self.checksum + "  " + relative + "\n")
                with self.assertRaises(ValueError):
                    ARTIFACTS._verify_file_manifest(self.root)
                if alias.is_symlink():
                    alias.unlink()
        self.manifest.write_text((self.checksum + "  ./notice.txt\n") * 2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            ARTIFACTS._verify_file_manifest(self.root)

    def test_control_files_cannot_follow_symlinks_before_parsing(self):
        (self.root / "metadata.json").symlink_to(self.member)
        with self.assertRaisesRegex(ValueError, "symlink"):
            ARTIFACTS.verify(self.root, source=self.root, component="postgres", version="2.3.0")

    def test_unrecorded_dangling_and_directory_symlinks_fail(self):
        for name, target in (("dangling", self.root / "absent"), ("directory-link", Path(tempfile.gettempdir()))):
            with self.subTest(name=name):
                link = self.root / name
                link.symlink_to(target)
                try:
                    with self.assertRaisesRegex(ValueError, "symlink"):
                        ARTIFACTS._verify_file_manifest(self.root)
                finally:
                    link.unlink()

    def test_unrecorded_fifo_fails_without_reading_or_blocking(self):
        os.mkfifo(self.root / "pipe")
        with self.assertRaisesRegex(ValueError, "Non-regular"):
            ARTIFACTS._verify_file_manifest(self.root)


if __name__ == "__main__":
    unittest.main()
