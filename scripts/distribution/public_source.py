"""Require the immutable public source bundle before any infrastructure push."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

try:
    from .source_metadata import source_files
except ImportError:
    from source_metadata import source_files

MAX_BYTES = 2_000_000_000
ASSET_PATH = r"/PatrikSi/threatlens/releases/download/sources-postgres-([0-9]+\.[0-9]+)-([a-f0-9]{12})/postgres-\1-apt-sources\.zip"


def valid_artifact(record: object) -> bool:
    if not isinstance(record, dict) or not isinstance(record.get("url"), str):
        return False
    try:
        parsed = urlsplit(record["url"])
        matched = re.fullmatch(ASSET_PATH, parsed.path)
        hashes = (record["sha256"], record["source_manifest_sha256"])
        return bool(parsed.scheme == "https" and parsed.netloc == "github.com" and not parsed.query
                    and not parsed.fragment and matched and all(isinstance(value, str) and
                    re.fullmatch(r"[a-f0-9]{64}", value) for value in hashes)
                    and matched[2] == record["source_manifest_sha256"][:12]
                    and type(record["bytes"]) is int and 0 < record["bytes"] <= MAX_BYTES)
    except (KeyError, TypeError, ValueError):
        return False


class PublicAssetRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        parsed = urlsplit(new_url)
        if (parsed.scheme != "https" or parsed.hostname not in {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
                or parsed.username or parsed.password or parsed.port not in (None, 443)):
            raise ValueError("Source asset redirected outside the public release hosts")
        return super().redirect_request(request, response, code, message, headers, new_url)


def verify_archive(archive: Path, artifact: dict, *, source_lock: Path, coverage: Path) -> dict:
    if not valid_artifact(artifact) or archive.stat().st_size != artifact["bytes"]:
        raise ValueError("Public source archive identity is invalid")
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != artifact["sha256"]:
            raise ValueError("Public source archive checksum differs")
    source_bytes, coverage_bytes = source_lock.read_bytes(), coverage.read_bytes()
    if hashlib.sha256(source_bytes).hexdigest() != artifact["source_manifest_sha256"]:
        raise ValueError("Public source archive belongs to another source lock")
    locked, covered = json.loads(source_bytes), json.loads(coverage_bytes)
    if (covered["source_asset_manifest_id"] != artifact["source_manifest_sha256"]
            or covered["source_asset_url"] != artifact["url"]
            or covered["inventory_sha256"] != locked["inventory_sha256"]
            or set(covered["inventory_sha256"]) != {"linux/amd64", "linux/arm64"}):
        raise ValueError("Public source archive does not cover both selected images")
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Public source archive contains ambiguous members")
        for name, payload in (("source-lock.json", source_bytes), ("coverage.json", coverage_bytes)):
            if bundle.getinfo(name).file_size != len(payload) or bundle.read(name) != payload:
                raise ValueError("Public source archive controls differ")
        report_info = bundle.getinfo("verification.json")
        if report_info.file_size > 10000:
            raise ValueError("Invalid source verification report")
        report = json.loads(bundle.read("verification.json"))
        if (report.get("passed") is not True or report.get("source_manifest_sha256") != artifact["source_manifest_sha256"]
                or report.get("inventory_sha256") != covered["inventory_sha256"]
                or report.get("source_packages") != len(locked["sources"])):
            raise ValueError("Public source archive verification is incomplete")
        expected = {"source-lock.json", "coverage.json", "verification.json", "README.txt"}
        metadata_hashes = {}
        for origin, entry in locked["indexes"].items():
            metadata_hashes[f"metadata/{origin}/InRelease"] = entry["inrelease_sha256"]
            metadata_hashes[f"metadata/{origin}/{entry['index']}"] = entry["index_sha256"]
            metadata_hashes["metadata/" + entry["keyring"]] = entry["keyring_sha256"]
        expected.update(metadata_hashes)
        for name, sha in metadata_hashes.items():
            with bundle.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                    raise ValueError("Public source metadata bytes differ")
        count = 0
        for source in locked["sources"]:
            for row in source_files(source).values():
                name = "packages/" + source["origin"] + "/" + source["directory"] + "/" + row["file"]
                expected.add(name)
                if bundle.getinfo(name).file_size != row["size"]:
                    raise ValueError("Public source member size differs")
                with bundle.open(name) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
                        raise ValueError("Public source member checksum differs")
                count += 1
        if set(names) != expected:
            raise ValueError("Public source archive is incomplete or contains unrelated members")
        if report.get("source_files") != count:
            raise ValueError("Public source file coverage is incomplete")
    return {"passed": True, "sha256": artifact["sha256"], "bytes": artifact["bytes"],
            "source_manifest_sha256": artifact["source_manifest_sha256"], "source_files": count,
            "public_availability_verified": False,
            "scope": "Local corresponding-source archive bytes and coverage; no public availability or legal-clearance claim."}


def verify_public_source(artifact: dict, *, source_lock: Path, coverage: Path) -> dict:
    if not valid_artifact(artifact):
        raise ValueError("Pinned public source archive identity is required")
    request = urllib.request.Request(artifact["url"], headers={"User-Agent": "ThreatLens-public-source-check/1"})
    opener = urllib.request.build_opener(PublicAssetRedirects())
    # No GitHub token or other application credentials are sent. A private or
    # unavailable asset cannot satisfy the public binary-distribution gate.
    with tempfile.TemporaryDirectory(prefix="threatlens-public-source-") as temporary:
        archive = Path(temporary) / "sources.zip"
        with opener.open(request, timeout=60) as response, archive.open("xb") as stream:
            count = 0
            while chunk := response.read(1024 * 1024):
                count += len(chunk)
                if count > artifact["bytes"]:
                    raise ValueError("Public source download exceeds its pinned size")
                stream.write(chunk)
        result = verify_archive(archive, artifact, source_lock=source_lock, coverage=coverage)
        result.update(public_availability_verified=True,
                      scope="Anonymous public source download verified before binary publication; no legal-clearance claim.")
        return result
