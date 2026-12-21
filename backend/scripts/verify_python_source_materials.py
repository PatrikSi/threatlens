#!/usr/bin/env python3
"""Bind retained Python sdists to the exact delivered package sources."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path, PurePosixPath
import tarfile


def verify_package(record: dict, distribution) -> dict:
    if distribution.version != record["version"]:
        raise ValueError("Retained Python source version differs from the runtime")
    archive = Path(record["retained_source"])
    if hashlib.sha256(archive.read_bytes()).hexdigest() != record["source_sha256"]:
        raise ValueError("Retained Python source archive changed")
    matched = []
    prefix = record["archive_prefix"] + "/"
    with tarfile.open(archive) as source:
        members = {member.name: member for member in source.getmembers()}
        license_file = source.extractfile(prefix + record["license_file"])
        if license_file is None or hashlib.sha256(license_file.read()).hexdigest() != record["license_sha256"]:
            raise ValueError("Retained Python source license changed")
        for file in distribution.files or []:
            relative = PurePosixPath(str(file))
            if not relative.parts or relative.parts[0] != record["package"] or "__pycache__" in relative.parts:
                continue
            member = members.get(prefix + relative.as_posix())
            if member is None or not member.isfile():
                raise ValueError("Retained sdist lacks a delivered package file")
            expected = source.extractfile(member).read()
            actual = Path(distribution.locate_file(file)).read_bytes()
            if expected != actual:
                raise ValueError("Delivered Python package differs from the retained preferred source")
            matched.append(relative.as_posix())
    if not matched:
        raise ValueError("No delivered Python source files were verified")
    return {"package": record["package"], "version": record["version"], "source_sha256": record["source_sha256"],
            "matched_package_files": sorted(matched), "passed": True}


def verify(manifest: Path) -> dict:
    document = json.loads(manifest.read_text())
    if document.get("schema_version") != 1 or {row["package"] for row in document["packages"]} != {"certifi", "chardet"}:
        raise ValueError("Exact retained Python source manifest is required")
    return {"schema_version": 1, "passed": True, "legal_clearance": False,
            "packages": [verify_package(row, metadata.distribution(row["package"])) for row in document["packages"]],
            "scope": "Exact retained source/license and installed package-file comparison; not source-delivery or legal clearance"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("/app/compliance/python-sources.json"))
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    arguments.output.write_text(json.dumps(verify(arguments.manifest), indent=2) + "\n")
