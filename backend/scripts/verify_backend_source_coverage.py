#!/usr/bin/env python3
"""Fail a build when its actual Debian inventory escapes the delivered sources."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

KIND = "backend-apt-supplement"
PLATFORMS = {"linux/amd64", "linux/arm64"}


def source_pairs(rows: list, name="source") -> set:
    result = {(row[name], row["version"]) for row in rows}
    if not result or len(result) != len(rows):
        raise ValueError("Backend source coverage requires unique nonempty tuples")
    return result


def verify_inventory(inventory: bytes, *, platform: str, compliance: Path) -> dict:
    lock_bytes = (compliance / "backend-apt-source-packages.json").read_bytes()
    lock = json.loads(lock_bytes)
    covered = json.loads((compliance / "backend-apt-source-coverage.json").read_text())
    access = json.loads((compliance / "backend-apt-source-access.json").read_text())
    manifest = hashlib.sha256(lock_bytes).hexdigest()
    digest = hashlib.sha256(inventory).hexdigest()
    expected_url = f"https://github.com/PatrikSi/threatlens/releases/download/sources-backend-apt-{manifest[:12]}/backend-apt-sources.zip"
    artifact = access["source_artifact"]
    shared, extra = source_pairs(lock["shared_sources"]), source_pairs(lock["sources"])
    if (any(row.get("schema_version") != 1 or row.get("kind") != KIND for row in (lock, covered, access))
            or covered.get("coverage_complete") is not True or platform not in PLATFORMS
            or set(lock["inventory_sha256"]) != PLATFORMS or lock["inventory_sha256"] != covered["inventory_sha256"]
            or covered["inventory_sha256"][platform] != digest
            or covered["source_asset_manifest_id"] != manifest or access["source_manifest_sha256"] != manifest
            or covered["source_asset_url"] != expected_url or artifact["url"] != expected_url
            or artifact["source_manifest_sha256"] != manifest
            or not re.fullmatch(r"[a-f0-9]{64}", artifact["sha256"])
            or type(artifact["bytes"]) is not int or artifact["bytes"] <= 0
            or access["shared_pg_artifact"] != lock["shared_pg_artifact"]
            or lock["shared_pg_artifact"]["source_manifest_sha256"] != lock["shared_pg_source_manifest_sha256"]
            or shared & extra or source_pairs(covered["sources"], "package") != shared | extra):
        raise ValueError("Actual backend inventory or retained source-access controls differ")
    actual, packages = set(), set()
    for line in inventory.decode().splitlines():
        row = line.split("\t")
        if (len(row) != 5 or row[2] not in {"all", platform.split("/")[1]} or row[0] in packages
                or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9]+)?", row[0])
                or not re.fullmatch(r"[!-~]+", row[1]) or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", row[3])
                or not re.fullmatch(r"[!-~]+", row[4])):
            raise ValueError("Backend inventory contains invalid or duplicated package/source fields")
        packages.add(row[0])
        actual.add((row[3], row[4]))
    if not actual or not actual <= shared | extra:
        raise ValueError("Actual backend source versions are not completely covered")
    return {"schema_version": 1, "kind": KIND, "passed": True, "coverage_complete": True,
            "platform": platform, "inventory_sha256": digest, "source_manifest_sha256": manifest,
            "binary_packages": len(packages), "source_packages": len(actual),
            "source_artifact": artifact, "shared_pg_artifact": lock["shared_pg_artifact"],
            "public_availability_verified": False, "legal_clearance": False,
            "scope": "Actual delivered backend APT inventory-to-source coverage only; public availability and runtime qualification are separate"}


def verify(compliance: Path) -> dict:
    architecture = subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True, check=True).stdout.strip()
    raw = subprocess.run(["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${Architecture}\t${source:Package}\t${source:Version}\n"],
                         capture_output=True, check=True).stdout
    inventory = b"\n".join(sorted(raw.splitlines())) + b"\n"
    return verify_inventory(inventory, platform="linux/" + architecture, compliance=compliance)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compliance", type=Path, default=Path("/app/compliance"))
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    arguments.output.write_text(json.dumps(verify(arguments.compliance), indent=2) + "\n")
