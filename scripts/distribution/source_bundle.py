#!/usr/bin/env python3
"""Collect exact PostgreSQL APT sources; verify bytes before durable publication."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

try:
    from .source_metadata import ORIGINS, checksums, cleartext, digest, records, source_files, verify_metadata
except ImportError:
    from source_metadata import ORIGINS, checksums, cleartext, digest, records, source_files, verify_metadata


class OfficialRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        parsed = urlsplit(new_url)
        hosts = {urlsplit(value[0]).hostname for value in ORIGINS.values()}
        if parsed.scheme != "https" or parsed.hostname not in hosts or parsed.username or parsed.password or parsed.port not in (None, 443):
            raise ValueError("Source download redirected outside official HTTPS origins")
        return super().redirect_request(request, response, code, message, headers, new_url)


def safe_tree(root: Path) -> None:
    if any(path.is_symlink() for path in (root, *root.parents)) or any(path.is_symlink() for path in root.rglob("*")):
        raise ValueError("Source output must not contain or traverse symlinks")


def expected_paths(lock: dict) -> set[str]:
    paths = {"source-lock.json", "coverage.json", "verification.json", "README.txt"}
    for origin, entry in lock["indexes"].items():
        paths.update({f"metadata/{origin}/InRelease", f"metadata/{origin}/{entry['index']}",
                      "metadata/" + entry["keyring"]})
    for source in lock["sources"]:
        for name in source_files(source):
            paths.add("packages/" + source["origin"] + "/" + source["directory"] + "/" + name)
    return paths


def retrieve(url: str, target: Path, expected: dict) -> None:
    if target.exists() or target.is_symlink():
        if target.stat().st_size == expected["size"] and digest(target) == expected["sha256"]:
            return
        raise ValueError("Existing source bytes differ from the lock")
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ThreatLens-source-materials/1"})
    opener = urllib.request.build_opener(OfficialRedirects())
    temporary = None
    try:
        with opener.open(request, timeout=60) as response, tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            observed, size = hashlib.sha256(), 0
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > expected["size"]:
                    raise ValueError("Source archive exceeds the authenticated size")
                stream.write(chunk)
                observed.update(chunk)
            if size != expected["size"] or observed.hexdigest() != expected["sha256"]:
                raise ValueError("Source archive checksum or size differs")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def verify_sources(lock: dict, root: Path) -> int:
    pairs, count = set(), 0
    for source in lock["sources"]:
        pair = source["source"], source["version"]
        if pair in pairs or source["origin"] not in ORIGINS:
            raise ValueError("Duplicated or unknown source subject")
        pairs.add(pair)
        files = source_files(source)
        directory = root / "packages" / source["origin"] / source["directory"]
        for name, row in files.items():
            path = directory / name
            if digest(path) != row["sha256"] or path.stat().st_size != row["size"]:
                raise ValueError("Source package bytes differ from the authenticated index")
            count += 1
        descriptor = next(name for name in files if name.endswith(".dsc"))
        parsed = list(records(cleartext((directory / descriptor).read_text()).splitlines()))
        if (len(parsed) != 1 or (parsed[0].get("Source"), parsed[0].get("Version")) != pair
                or checksums(parsed[0]["Checksums-Sha256"]) != {name: row for name, row in files.items() if name != descriptor}):
            raise ValueError("Source descriptor does not cover every authenticated member")
    return count


def _collect(*, source_lock: Path, coverage: Path, metadata: Path, output: Path, verify_only: bool = False) -> dict:
    lock = json.loads(source_lock.read_text())
    covered = json.loads(coverage.read_text())
    pairs = {(row["source"], row["version"]) for row in lock["sources"]}
    if (not pairs or len(pairs) != len(covered["sources"]) or covered.get("schema_version") != 1 or covered["source_asset_manifest_id"] != digest(source_lock)
            or covered["inventory_sha256"] != lock["inventory_sha256"]
            or len(pairs) != len(lock["sources"])
            or set(covered["inventory_sha256"]) != {"linux/amd64", "linux/arm64"}
            or {(row["package"], row["version"]) for row in covered["sources"]} != pairs):
        raise ValueError("Source coverage differs from the actual two-platform source lock")
    safe_tree(output)
    allowed = expected_paths(lock)
    if any(str(path.relative_to(output)) not in allowed for path in output.rglob("*") if path.is_file()):
        raise ValueError("Source output contains unrelated files")
    verify_metadata(lock, metadata)
    output.mkdir(parents=True, exist_ok=True)
    if not verify_only:
        for name, origin in lock["indexes"].items():
            destination = output / "metadata" / name
            destination.mkdir(parents=True, exist_ok=True)
            for file in ("InRelease", origin["index"]):
                shutil.copyfile(metadata / name / file, destination / file)
            shutil.copyfile(metadata / origin["keyring"], output / "metadata" / origin["keyring"])
        shutil.copyfile(source_lock, output / "source-lock.json")
        shutil.copyfile(coverage, output / "coverage.json")
        work = []
        for source in lock["sources"]:
            base = ORIGINS[source["origin"]][0]
            for name, row in source_files(source).items():
                relative = source["directory"] + "/" + name
                path = output / "packages" / source["origin"] / relative
                work.append((base + relative, path, row))
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(retrieve, *row) for row in work]
            for future in futures:
                future.result()
    if digest(output / "source-lock.json") != digest(source_lock) or digest(output / "coverage.json") != digest(coverage):
        raise ValueError("Retained source controls differ")
    verify_metadata(lock, output / "metadata")
    count = verify_sources(lock, output)
    result = {"schema_version": 1, "passed": True, "source_manifest_sha256": digest(source_lock),
              "source_packages": len(pairs), "source_files": count,
              "inventory_sha256": covered["inventory_sha256"], "legal_clearance": False,
              "scope": "Exact APT source bytes and signed metadata only; downloaded content is never executed."}
    (output / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    (output / "README.txt").write_text(
        "Exact APT corresponding sources for the pinned ThreatLens PostgreSQL base.\n"
        "source-lock.json records both platform inventories and exact repository metadata.\n"
        "metadata/ retains signed InRelease, compressed Sources indexes and pinned public keyrings.\n"
        "packages/ retains each .dsc and every checksum-listed source member, unchanged.\n"
        "No downloaded source is extracted or executed by the collector.\n"
        "The image separately retains gosu/vendor sources, notices and ThreatLens build recipes\n"
        "under /usr/share/doc/threatlens-infrastructure/. OS package copyrights are also retained there.\n"
        "Verify the published archive checksum before use. To repeat offline verification with\n"
        "the matching repository collector and gpgv installed, run from this directory:\n"
        "python3 /path/to/threatlens/scripts/distribution/source_bundle.py --verify-only "
        "--source-lock source-lock.json --coverage coverage.json --metadata metadata --output .\n"
        "This proves the recorded bytes and coverage, not legal clearance or production behavior.\n")
    return result


def collect(*, source_lock: Path, coverage: Path, metadata: Path, output: Path, verify_only: bool = False) -> dict:
    safe_tree(output)
    output.mkdir(parents=True, exist_ok=True)
    # Invalidate a prior success before reading inputs or attempting re-verification.
    # A failed retry must not leave a machine-readable success receipt behind.
    failed = {"schema_version": 1, "passed": False, "legal_clearance": False,
              "reason": "Source collection or re-verification is incomplete"}
    with tempfile.NamedTemporaryFile(mode="w", dir=output, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(failed, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, output / "verification.json")
    return _collect(source_lock=source_lock, coverage=coverage, metadata=metadata,
                    output=output, verify_only=verify_only)


def package(directory: Path, target: Path) -> None:
    if target.exists() or target.is_symlink():
        raise ValueError("Source archive must not overwrite an existing artifact")
    safe_tree(directory)
    lock = json.loads((directory / "source-lock.json").read_text())
    actual = {str(path.relative_to(directory)) for path in directory.rglob("*") if path.is_file()}
    if actual != expected_paths(lock):
        raise ValueError("Only the complete verified source set may be packaged")
    report = json.loads((directory / "verification.json").read_text())
    if report.get("passed") is not True or report.get("source_manifest_sha256") != digest(directory / "source-lock.json"):
        raise ValueError("A completed source verification receipt is required")
    verify_metadata(lock, directory / "metadata")
    verify_sources(lock, directory)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as archive:
            for name in sorted(actual):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.external_attr = 0o100644 << 16
                with (directory / name).open("rb") as source, archive.open(info, "w") as destination:
                    shutil.copyfileobj(source, destination, 1024 * 1024)
        os.link(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-lock", "coverage", "metadata", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--package", type=Path)
    options = vars(parser.parse_args())
    archive = options.pop("package")
    try:
        report = collect(**options)
        if archive is not None:
            package(options["output"], archive)
        print(json.dumps(report))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Source collection failed: {type(error).__name__}; responses withheld\n")


if __name__ == "__main__":
    raise SystemExit(main())
