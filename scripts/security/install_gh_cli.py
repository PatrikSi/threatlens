#!/usr/bin/env python3
"""Install the checksum-pinned attestation verifier into an explicit task directory."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import Request, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from distribution.public_source import PublicAssetRedirects

VERSION = "2.108.0"
ARCHIVE_SHA256 = "09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e"
BINARY_SHA256 = "2b97bfda7384af0f6015b4dbe90e5179e85d875e0f074d83b29a38c62ac11bba"
LICENSE_SHA256 = "6da4adc42392c8485e40b4251c7e332fc3352df1947c9ffade71dd60b14a7a4f"
URL = f"https://github.com/cli/cli/releases/download/v{VERSION}/gh_{VERSION}_linux_amd64.tar.gz"
MAX_BYTES = 64 * 1024 * 1024


def archive_members(raw: bytes) -> tuple[bytes, bytes]:
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Pinned GitHub CLI archive bytes differ")
    result = []
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for suffix in ("bin/gh", "LICENSE"):
            member = archive.getmember(f"gh_{VERSION}_linux_amd64/{suffix}")
            if not member.isfile() or not 0 < member.size <= MAX_BYTES:
                raise ValueError("Pinned verifier member is not a bounded regular file")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError("Pinned verifier member is absent")
            with stream:
                result.append(stream.read(MAX_BYTES + 1))
    if (hashlib.sha256(result[0]).hexdigest() != BINARY_SHA256
            or hashlib.sha256(result[1]).hexdigest() != LICENSE_SHA256):
        raise ValueError("Pinned GitHub CLI executable or notice differs")
    return result[0], result[1]


def download() -> bytes:
    request = Request(URL, headers={"User-Agent": "ThreatLens-pinned-verifier/1"})
    with build_opener(PublicAssetRedirects()).open(request, timeout=60) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Pinned verifier download exceeds its byte budget")
    return raw


def install(output: Path, *, downloader=download) -> dict:
    if platform.system() != "Linux" or platform.machine() not in {"x86_64", "amd64"}:
        raise ValueError("This pinned verifier installation requires Linux amd64")
    receipt = {"version": VERSION, "archive_sha256": ARCHIVE_SHA256,
               "binary_sha256": BINARY_SHA256, "url": URL, "license": "MIT", "license_sha256": LICENSE_SHA256}
    if output.exists() or output.is_symlink():
        binary, control, notice = output / "bin/gh", output / "installation.json", output / "LICENSE"
        if (output.is_symlink() or (output / "bin").is_symlink() or binary.is_symlink()
                or control.is_symlink() or notice.is_symlink()
                or not binary.is_file() or not control.is_file() or not notice.is_file()
                or json.loads(control.read_text()) != receipt
                or hashlib.sha256(binary.read_bytes()).hexdigest() != BINARY_SHA256
                or hashlib.sha256(notice.read_bytes()).hexdigest() != LICENSE_SHA256):
            raise ValueError("Existing verifier directory differs; it will not be overwritten")
        return receipt
    binary, license_text = archive_members(downloader())
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".threatlens-gh-", dir=output.parent) as temporary:
        staging = Path(temporary) / "tool"
        (staging / "bin").mkdir(parents=True)
        (staging / "bin/gh").write_bytes(binary)
        (staging / "bin/gh").chmod(0o755)
        (staging / "LICENSE").write_bytes(license_text)
        (staging / "installation.json").write_text(json.dumps(receipt, indent=2) + "\n")
        os.rename(staging, output)
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = install(args.output)
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError):
        parser.exit(1, "Pinned attestation verifier installation failed; remote responses withheld\n")
    print(f"Verified GitHub CLI {result['version']} in the explicit task directory")


if __name__ == "__main__":
    main()
