#!/usr/bin/env python3
"""Verify an exported infrastructure provenance bundle against its source lock.

This verifies engineering materials, not license clearance or runtime security.
It never extracts source archives or executes their contents.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _verify_bundle_layout(bundle: Path) -> None:
    if bundle.is_symlink() or not bundle.is_dir():
        raise ValueError("Unsafe bundle directory")
    pending = [bundle]
    while pending:
        directory = pending.pop()
        # Explicit traversal propagates unreadable-directory errors instead of
        # silently omitting payloads. Never follow links, including broken ones.
        for path in directory.iterdir():
            if path.is_symlink():
                raise ValueError("Unsafe symlink in bundle payload")
            if path.is_dir():
                pending.append(path)
            elif not path.is_file():
                raise ValueError("Non-regular bundle payload")


def _verify_file_manifest(bundle: Path) -> int:
    _verify_bundle_layout(bundle)
    recorded = set()
    for line in (bundle / "files.sha256").read_text().splitlines():
        checksum, relative = line.split("  ", 1)
        path = bundle / relative
        if (not re.fullmatch(r"[a-f0-9]{64}", checksum) or Path(relative).is_absolute()
                or ".." in Path(relative).parts or path.is_symlink()
                or not path.resolve().is_relative_to(bundle.resolve()) or relative in recorded):
            raise ValueError("Unsafe or duplicate bundle manifest member")
        if not path.is_file() or digest(path) != checksum:
            raise ValueError("Bundle member is absent or changed")
        recorded.add(relative)
    actual = {"./" + str(path.relative_to(bundle)) for path in bundle.rglob("*")
              if path.is_file() and path.relative_to(bundle) != Path("files.sha256")}
    if recorded != actual:
        raise ValueError("Bundle manifest does not describe every file")
    return len(recorded)


def _verify_source_coverage(bundle: Path) -> None:
    coverage = json.loads((bundle / "postgres-source-coverage.json").read_text())
    covered = json.loads((bundle / "source-coverage-report.json").read_text())
    sources = {(row["package"], row["version"]) for row in coverage["sources"]}
    expected = "".join("inventory\t" + platform + "\t" + checksum + "\n"
                       for platform, checksum in sorted(coverage["inventory_sha256"].items()))
    expected += "".join("source\t" + package + "\t" + version + "\n" for package, version in sorted(sources))
    if (coverage.get("schema_version") != 1 or not sources or len(sources) != len(coverage["sources"])
            or (bundle / "postgres-source-coverage.tsv").read_text() != expected):
        raise ValueError("PostgreSQL JSON and TSV source coverage disagree")
    rows = [line.split("\t") for line in (bundle / "os-packages.tsv").read_text().splitlines()]
    if not rows or any(len(row) != 5 for row in rows):
        raise ValueError("PostgreSQL package inventory is malformed")
    actual = {(row[3], row[4]) for row in rows}
    if (not actual <= sources or covered.get("source_tuple_count") != len(actual)
            or covered.get("covered") is not True or covered.get("schema_version") != 1
            or covered.get("inventory_sha256") != digest(bundle / "os-packages.tsv")
            or coverage["inventory_sha256"].get(covered.get("platform")) != covered.get("inventory_sha256")
            or covered.get("coverage_json_sha256") != digest(bundle / "postgres-source-coverage.json")
            or covered.get("coverage_tsv_sha256") != digest(bundle / "postgres-source-coverage.tsv")):
        raise ValueError("PostgreSQL package source coverage does not bind the exported inventory")


def verify(bundle: Path, *, source: Path, component: str, version: str) -> dict:
    if component != "postgres":
        raise ValueError("Only the owned PostgreSQL image has a ThreatLens infrastructure material bundle")
    _verify_bundle_layout(bundle)
    for relative in ("metadata.json", "sources.lock.json", "files.sha256"):
        path = bundle / relative
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000
                or not path.resolve().is_relative_to(bundle.resolve())):
            raise ValueError("Missing or unsafe bundle control file")
    metadata = json.loads((bundle / "metadata.json").read_text())
    lock = json.loads((bundle / "sources.lock.json").read_text())
    expected = json.loads((source / "sources.lock.json").read_text())
    if lock != expected:
        raise ValueError("Exported source lock differs from the reviewed build context")
    subject = lock["components"][component]
    if (not isinstance(metadata, dict) or metadata.get("schema_version") != 1 or metadata.get("component") != component
            or metadata.get("app_version") != version
            or metadata.get("server_version") != subject["server_version"]
            or metadata.get("source_lock_sha256") != digest(bundle / "sources.lock.json")):
        raise ValueError("Infrastructure component/version/source identity mismatch")
    for key in ("server_binary_sha256", "entrypoint_sha256"):
        if not re.fullmatch(r"[a-f0-9]{64}", metadata.get(key, "")):
            raise ValueError("Missing runtime file identity")
    verified_files = _verify_file_manifest(bundle)
    if set(lock["components"]) != {"postgres"}:
        raise ValueError("Infrastructure source lock must describe only the owned PostgreSQL image")
    for kind in ("postgres",):
        if (bundle / f"build/recipes/{kind}.Dockerfile").read_bytes() != (source / f"recipes/{kind}.Dockerfile").read_bytes():
            raise ValueError("Local build recipe differs from the reviewed source")
        for item in lock["components"][kind]["upstream_build_source"]["files"]:
            if digest(bundle / "upstream" / kind / item["file"]) != item["sha256"]:
                raise ValueError("Upstream recipe/notice source mismatch")
    for relative in ("README.md", "MODIFICATIONS.txt", "LICENSE.threatlens.txt", "build/generate-metadata.sh",
                     "build/verify-postgres-source-coverage.sh", "postgres-source-coverage.json", "postgres-source-coverage.tsv"):
        local = source / relative.removeprefix("build/")
        if (bundle / relative).read_bytes() != local.read_bytes():
            raise ValueError("Local notice/build source mismatch")
    _verify_source_coverage(bundle)
    helper = subject["helper"]
    if digest(bundle / "sources/gosu-source.tar.gz") != helper["source_archive_sha256"]:
        raise ValueError("gosu source archive mismatch")
    for relative, checksum in helper["legal_files_sha256"].items():
        if digest(bundle / "licenses" / relative) != checksum:
            raise ValueError("gosu/Go dependency notice mismatch")
    if not (bundle / "sources/gosu-vendor.tar.gz").is_file():
        raise ValueError("Missing materialized gosu module sources")
    return {"passed": True, "component": component, "app_version": version,
            "verified_files": verified_files, "legal_clearance": False,
            "qualification": "Source/material integrity only; runtime, source-delivery and license-use obligations are separate."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=Path("docker/infrastructure"))
    parser.add_argument("--component", choices=("postgres",), required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.bundle, source=args.source, component=args.component, version=args.version)))


if __name__ == "__main__":
    main()
