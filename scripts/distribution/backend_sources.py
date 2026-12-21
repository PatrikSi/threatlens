#!/usr/bin/env python3
"""Collect a distinct backend APT supplement bound to shared PostgreSQL sources."""
from __future__ import annotations

import argparse
import gzip
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import urllib.request
import zipfile

try:
    from . import source_metadata as metadata_api
    from .public_source import PublicAssetRedirects, valid_artifact as valid_pg_artifact
    from .source_bundle import expected_paths, retrieve, verify_sources
except ImportError:
    import source_metadata as metadata_api
    from public_source import PublicAssetRedirects, valid_artifact as valid_pg_artifact
    from source_bundle import expected_paths, retrieve, verify_sources

KIND = "backend-apt-supplement"
PLATFORMS = {"linux/amd64", "linux/arm64"}
MAX_BYTES = 256_000_000
SHARED = {"shared-source-lock.json", "shared-coverage.json", "shared-artifact.json"}


def load(path: Path) -> dict:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("An object source control is required")
    return value


def safe_tree(root: Path) -> None:
    for path in (root, *root.parents, *root.rglob("*")):
        if path.is_symlink() or path.exists() and not (path.is_dir() or stat.S_ISREG(path.stat().st_mode)):
            raise ValueError("Source materials require regular files and directories without symlinks")


def pairs(rows: list, key="source") -> set[tuple[str, str]]:
    if not isinstance(rows, list) or not rows:
        raise ValueError("Nonempty unique source tuples are required")
    result = set()
    for row in rows:
        name, version = row[key], row["version"]
        if (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", name)
                or not isinstance(version, str) or not re.fullmatch(r"[!-~]+", version) or (name, version) in result):
            raise ValueError("Invalid or duplicated source tuple")
        result.add((name, version))
    return result


def asset_url(manifest: str) -> str:
    return f"https://github.com/PatrikSi/threatlens/releases/download/sources-backend-apt-{manifest[:12]}/backend-apt-sources.zip"


def inventory_pairs(path: Path, platform: str) -> set[tuple[str, str]]:
    result, binaries = set(), set()
    for line in path.read_text().splitlines():
        row = line.split("\t")
        if (len(row) != 5 or row[2] not in {"all", platform.split("/")[1]}
                or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9]+)?", row[0])
                or not re.fullmatch(r"[!-~]+", row[1]) or row[0] in binaries):
            raise ValueError("Actual backend inventory fields, architecture or binary tuple are invalid")
        binaries.add(row[0])
        result.update(pairs([{"source": row[3], "version": row[4]}]))
    if not result:
        raise ValueError("Actual backend inventory cannot be empty")
    return result


def authenticate_supplement(lock: dict, shared: dict, directory: Path) -> None:
    # Authenticate the real PG controls and snapshots first. The backend lock
    # keeps its own kind; it is never passed off as a PostgreSQL source lock.
    metadata_api.verify_metadata(shared, directory)
    if lock["indexes"] != shared["indexes"]:
        raise ValueError("Backend sources require the identical authenticated repository snapshots")
    for origin, entry in lock["indexes"].items():
        selected = {(row["source"], row["version"]): row for row in lock["sources"] if row["origin"] == origin}
        found = set()
        opener = gzip.open if entry["index"].endswith(".gz") else lzma.open
        with opener(directory / origin / entry["index"], "rt") as stream:
            for row in metadata_api.records(stream):
                pair = row.get("Package"), row.get("Version")
                if pair in selected:
                    source = selected[pair]
                    if (pair in found or row["Directory"] != source["directory"]
                            or metadata_api.checksums(row["Checksums-Sha256"]) != metadata_api.source_files(source)):
                        raise ValueError("Supplemental source differs from the authenticated index")
                    found.add(pair)
        if found != set(selected):
            raise ValueError("Supplemental exact source version is absent from the authenticated index")


def controls(source_lock: Path, coverage: Path, shared_source_lock: Path, shared_coverage: Path,
             shared_artifact: Path, inventories: dict[str, Path], *, allow_partial=False) -> tuple[dict, dict, dict, bool]:
    lock, covered, shared, pg_covered, artifact = map(load, (source_lock, coverage, shared_source_lock, shared_coverage, shared_artifact))
    manifest = metadata_api.digest(source_lock)
    shared_hash = metadata_api.digest(shared_source_lock)
    if lock.get("schema_version") != 1 or lock.get("kind") != KIND or covered.get("kind") != KIND:
        raise ValueError("A typed backend APT supplement is required")
    common, additional, pg_pairs = pairs(lock["shared_sources"]), pairs(lock["sources"]), pairs(shared["sources"])
    if (common & additional or not common <= pg_pairs or additional & pg_pairs
            or lock["shared_pg_source_manifest_sha256"] != shared_hash
            or artifact != lock["shared_pg_artifact"] or not valid_pg_artifact(artifact)
            or artifact["source_manifest_sha256"] != shared_hash
            or pg_covered.get("schema_version") != 1
            or pg_covered["source_asset_manifest_id"] != shared_hash
            or pg_covered["source_asset_url"] != artifact["url"]
            or pg_covered["inventory_sha256"] != shared["inventory_sha256"]
            or set(pg_covered["inventory_sha256"]) != PLATFORMS
            or pairs(pg_covered["sources"], "package") != pg_pairs):
        raise ValueError("Shared PostgreSQL sources/artifact identity differ or source sets overlap")
    hashes = lock["inventory_sha256"]
    if (not isinstance(hashes, dict) or not hashes or not set(hashes) <= PLATFORMS
            or set(inventories) != set(hashes)
            or any(not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha) for sha in hashes.values())):
        raise ValueError("Exact actual backend platform inventories are required")
    complete = set(hashes) == PLATFORMS
    if not complete and not allow_partial:
        raise ValueError("Both actual backend platform inventories are required")
    observed = set()
    for platform, path in inventories.items():
        if metadata_api.digest(path) != hashes[platform]:
            raise ValueError("Actual backend inventory hash differs")
        observed.update(inventory_pairs(path, platform))
    if (observed != common | additional or covered.get("schema_version") != 1
            or covered.get("coverage_complete") is not complete
            or covered["source_asset_manifest_id"] != manifest or covered["source_asset_url"] != asset_url(manifest)
            or covered["inventory_sha256"] != hashes or pairs(covered["sources"], "package") != observed):
        raise ValueError("Backend source coverage differs from the exact complete inventory union")
    return lock, shared, artifact, complete


def members(lock: dict) -> set[str]:
    return expected_paths(lock) | SHARED | {"inventories/" + platform.replace("/", "-") + ".tsv" for platform in lock["inventory_sha256"]}


def receipt(lock: dict, manifest: str, complete: bool, files: int) -> dict:
    return {"schema_version": 1, "kind": KIND, "passed": complete, "source_bytes_verified": True,
            "coverage_complete": complete, "publishable": False, "public_availability_verified": False,
            "source_manifest_sha256": manifest, "inventory_sha256": lock["inventory_sha256"],
            "shared_pg_source_manifest_sha256": lock["shared_pg_source_manifest_sha256"],
            "shared_pg_artifact": lock["shared_pg_artifact"], "shared_source_packages": len(lock["shared_sources"]),
            "supplemental_source_packages": len(lock["sources"]), "supplemental_source_files": files,
            "legal_clearance": False,
            "scope": "Exact backend APT supplement plus pinned shared PG source relation; partial preparation is never complete/publication qualification"}


def _write(path: Path, value: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(value, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def collect(*, source_lock: Path, coverage: Path, shared_source_lock: Path, shared_coverage: Path,
            shared_artifact: Path, inventories: dict[str, Path], metadata: Path, output: Path,
            verify_only=False, allow_partial=False) -> dict:
    safe_tree(output)
    output.mkdir(parents=True, exist_ok=True)
    _write(output / "verification.json", {"schema_version": 1, "kind": KIND, "passed": False,
        "coverage_complete": False, "publishable": False, "reason": "Collection or verification is incomplete"})
    lock, shared, _artifact, complete = controls(source_lock, coverage, shared_source_lock, shared_coverage,
                                               shared_artifact, inventories, allow_partial=allow_partial)
    allowed = members(lock)
    if any(str(path.relative_to(output)) not in allowed for path in output.rglob("*") if path.is_file()):
        raise ValueError("Backend source preparation contains unrelated files")
    authenticate_supplement(lock, shared, metadata)
    files = {"source-lock.json": source_lock, "coverage.json": coverage, "shared-source-lock.json": shared_source_lock,
             "shared-coverage.json": shared_coverage, "shared-artifact.json": shared_artifact}
    files.update({"inventories/" + platform.replace("/", "-") + ".tsv": path for platform, path in inventories.items()})
    if not verify_only:
        for name, path in files.items():
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.resolve() != path.resolve():
                shutil.copyfile(path, target)
        for origin, entry in lock["indexes"].items():
            for name in (origin + "/InRelease", origin + "/" + entry["index"], entry["keyring"]):
                target = output / "metadata" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(metadata / name, target)
        for source in lock["sources"]:
            for name, entry in metadata_api.source_files(source).items():
                relative = source["directory"] + "/" + name
                retrieve(metadata_api.ORIGINS[source["origin"]][0] + relative,
                         output / "packages" / source["origin"] / relative, entry)
    for name, path in files.items():
        if metadata_api.digest(output / name) != metadata_api.digest(path):
            raise ValueError("Retained backend source controls differ")
    authenticate_supplement(lock, shared, output / "metadata")
    report = receipt(lock, metadata_api.digest(source_lock), complete, verify_sources(lock, output))
    _write(output / "verification.json", report)
    (output / "README.txt").write_text(
        "ThreatLens backend APT supplement; this is not the PostgreSQL source archive.\n"
        "packages/ contains only supplemental exact descriptor/archive members.\n"
        "shared-source-lock.json, shared-coverage.json and shared-artifact.json bind shared sources\n"
        "to the separate exact public PostgreSQL source asset, which remains necessary.\n"
        "inventories/ contains the actual platform package/source tuples; metadata/ retains signed indexes.\n"
        "A partial preparation has passed=false and coverage_complete=false and cannot be packaged.\n"
        "Source bytes are never executed. Public availability and legal disposition are separate gates.\n")
    return report


def verify_directory(directory: Path) -> dict:
    safe_tree(directory)
    lock = load(directory / "source-lock.json")
    if {str(path.relative_to(directory)) for path in directory.rglob("*") if path.is_file()} != members(lock):
        raise ValueError("Only the exact complete backend source members may be packaged")
    saved = load(directory / "verification.json")
    if saved.get("passed") is not True or saved.get("coverage_complete") is not True:
        raise ValueError("Partial backend source preparations cannot be packaged")
    lock, shared, _artifact, complete = controls(directory / "source-lock.json", directory / "coverage.json",
        directory / "shared-source-lock.json", directory / "shared-coverage.json", directory / "shared-artifact.json",
        {platform: directory / "inventories" / (platform.replace("/", "-") + ".tsv") for platform in lock["inventory_sha256"]})
    authenticate_supplement(lock, shared, directory / "metadata")
    actual = receipt(lock, metadata_api.digest(directory / "source-lock.json"), complete, verify_sources(lock, directory))
    if saved != actual:
        raise ValueError("Backend source receipt differs from actual verified bytes and coverage")
    return actual


def package(directory: Path, target: Path) -> dict:
    if target.exists() or target.is_symlink():
        raise ValueError("Backend source archive must not overwrite an existing artifact")
    report = verify_directory(directory)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as archive:
            for name in sorted(members(load(directory / "source-lock.json"))):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.external_attr = 0o100644 << 16
                with (directory / name).open("rb") as source, archive.open(info, "w") as destination:
                    shutil.copyfileobj(source, destination, 1024 * 1024)
        os.link(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"url": asset_url(report["source_manifest_sha256"]), "source_manifest_sha256": report["source_manifest_sha256"],
            "sha256": metadata_api.digest(target), "bytes": target.stat().st_size}


def valid_artifact(artifact: dict) -> bool:
    try:
        return (artifact.get("kind", KIND) == KIND and artifact["url"] == asset_url(artifact["source_manifest_sha256"])
                and all(re.fullmatch(r"[a-f0-9]{64}", artifact[key]) for key in ("source_manifest_sha256", "sha256"))
                and type(artifact["bytes"]) is int and 0 < artifact["bytes"] <= MAX_BYTES)
    except (AttributeError, KeyError, TypeError):
        return False


def verify_archive(archive: Path, artifact: dict, *, source_lock: Path | None = None,
                   coverage: Path, lock: Path | None = None) -> dict:
    if source_lock is not None and lock is not None and source_lock != lock:
        raise ValueError("Ambiguous expected backend source lock")
    source_lock = source_lock or lock
    if source_lock is None:
        raise ValueError("The canonical backend source lock is required")
    if (not valid_artifact(artifact) or metadata_api.digest(source_lock) != artifact["source_manifest_sha256"]
            or archive.stat().st_size != artifact["bytes"] or metadata_api.digest(archive) != artifact["sha256"]):
        raise ValueError("Backend source archive identity differs")
    expected = members(load(source_lock))
    with tempfile.TemporaryDirectory(prefix="threatlens-backend-apt-") as temporary, zipfile.ZipFile(archive) as source:
        names = source.namelist()
        if len(set(names)) != len(names) or set(names) != expected or sum(info.file_size for info in source.infolist()) > MAX_BYTES:
            raise ValueError("Backend source archive has incomplete, duplicate, excessive or unrelated members")
        for info in source.infolist():
            if stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError("Backend source archive contains a nonregular payload")
            target = Path(temporary) / info.filename
            if not target.resolve().is_relative_to(Path(temporary)):
                raise ValueError("Unsafe backend source archive path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(info) as incoming, target.open("xb") as outgoing:
                shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
        root = Path(temporary)
        if (root / "source-lock.json").read_bytes() != source_lock.read_bytes() or (root / "coverage.json").read_bytes() != coverage.read_bytes():
            raise ValueError("Backend archive controls differ")
        return verify_directory(root)


def verify_public_source(artifact: dict, *, source_lock: Path, coverage: Path) -> dict:
    if not valid_artifact(artifact):
        raise ValueError("A typed immutable backend source artifact is required")
    opener = urllib.request.build_opener(PublicAssetRedirects())
    with tempfile.TemporaryDirectory(prefix="threatlens-backend-public-") as temporary:
        path = Path(temporary) / "backend.zip"
        request = urllib.request.Request(artifact["url"], headers={"User-Agent": "ThreatLens-backend-source-check/1"})
        with opener.open(request, timeout=60) as response, path.open("xb") as stream:
            size = 0
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > artifact["bytes"]:
                    raise ValueError("Public backend source archive exceeds its pinned size")
                stream.write(chunk)
        report = verify_archive(path, artifact, source_lock=source_lock, coverage=coverage)
    return {**report, "public_availability_verified": True, "publishable": False,
            "shared_public_availability_verified": False,
            "scope": "Anonymous backend source download verified; separately verify the exact shared PG public artifact before publication"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-lock", "coverage", "shared-source-lock", "shared-coverage", "shared-artifact", "metadata", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--inventory", action="append", required=True, metavar="PLATFORM=TSV")
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--package", type=Path)
    options = vars(parser.parse_args())
    try:
        rows = [value.split("=", 1) for value in options.pop("inventory")]
        inventories = {platform: Path(path) for platform, path in rows}
        if len(inventories) != len(rows):
            raise ValueError("Duplicate platform inventory")
        target = options.pop("package")
        report = collect(**options, inventories=inventories)
        if target is not None:
            report["artifact"] = package(options["output"], target)
        print(json.dumps(report))
        return 0
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Backend source preparation failed: {type(error).__name__}; responses withheld\n")


if __name__ == "__main__":
    raise SystemExit(main())
