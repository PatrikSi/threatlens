from __future__ import annotations

import hashlib
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from security import install_gh_cli as tool


def fixture(*, link=False):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name, value in (("bin/gh", b"synthetic executable"), ("LICENSE", b"synthetic MIT notice")):
            member = tarfile.TarInfo(f"gh_{tool.VERSION}_linux_amd64/{name}")
            if link and name == "bin/gh":
                member.type, member.linkname = tarfile.SYMTYPE, "../../outside"
                archive.addfile(member)
            else:
                member.size = len(value)
                archive.addfile(member, io.BytesIO(value))
    return stream.getvalue()


class PinnedVerifierTests(unittest.TestCase):
    def test_only_exact_archive_and_binary_bytes_can_be_installed(self):
        raw = fixture()
        with patch.object(tool, "ARCHIVE_SHA256", hashlib.sha256(raw).hexdigest()), patch.object(
                tool, "BINARY_SHA256", hashlib.sha256(b"synthetic executable").hexdigest()), patch.object(
                tool, "LICENSE_SHA256", hashlib.sha256(b"synthetic MIT notice").hexdigest()):
            binary, notice = tool.archive_members(raw)
            self.assertEqual(binary, b"synthetic executable")
            self.assertEqual(notice, b"synthetic MIT notice")
            with self.assertRaises(ValueError):
                tool.archive_members(raw + b"tampering")
        with patch.object(tool, "ARCHIVE_SHA256", hashlib.sha256(raw).hexdigest()):
            with self.assertRaises(ValueError):
                tool.archive_members(raw)

    def test_archive_links_cannot_be_installed_as_an_executable(self):
        raw = fixture(link=True)
        with patch.object(tool, "ARCHIVE_SHA256", hashlib.sha256(raw).hexdigest()):
            with self.assertRaises(ValueError):
                tool.archive_members(raw)

    def test_install_is_idempotent_and_never_replaces_a_modified_tool(self):
        raw = fixture()
        with tempfile.TemporaryDirectory() as temporary, patch.object(
                tool, "ARCHIVE_SHA256", hashlib.sha256(raw).hexdigest()), patch.object(
                tool, "BINARY_SHA256", hashlib.sha256(b"synthetic executable").hexdigest()), patch.object(
                tool, "LICENSE_SHA256", hashlib.sha256(b"synthetic MIT notice").hexdigest()):
            output = Path(temporary) / "verifier"
            receipt = tool.install(output, downloader=lambda: raw)
            self.assertEqual(tool.install(output, downloader=lambda: self.fail("Must not download again")), receipt)
            binary = output / "bin/gh"
            self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
            notice = output / "LICENSE"
            notice.unlink()
            with self.assertRaises(ValueError):
                tool.install(output, downloader=lambda: raw)
            notice.write_bytes(b"modified notice")
            with self.assertRaises(ValueError):
                tool.install(output, downloader=lambda: raw)
            notice.write_bytes(b"synthetic MIT notice")
            binary.write_bytes(b"modified")
            with self.assertRaises(ValueError):
                tool.install(output, downloader=lambda: raw)
            self.assertEqual(binary.read_bytes(), b"modified")

    def test_platform_mismatch_does_not_download_or_mutate_a_directory(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(tool.platform, "machine", return_value="aarch64"):
            output = Path(temporary) / "verifier"
            with self.assertRaises(ValueError):
                tool.install(output, downloader=lambda: self.fail("Must not download"))
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
