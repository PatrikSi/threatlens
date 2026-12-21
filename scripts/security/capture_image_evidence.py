#!/usr/bin/env python3
"""Capture complete JSON/SPDX evidence for one exact first-party platform image.

Capture success establishes artifact/subject integrity, not vulnerability-policy
approval. The separate inventory gate must assess the retained raw artifacts.
Registry reads use REGISTRY_USERNAME/REGISTRY_PASSWORD; Trivy uses the existing
Docker login configuration, never inherited TRIVY_* scanner settings.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from datetime import date
from pathlib import Path

try:
    from .image_inventory import IMAGE, PLATFORMS, inventory, load_json
    from .image_registry import Registry, RegistryError
except ImportError:
    from image_inventory import IMAGE, PLATFORMS, inventory, load_json
    from image_registry import Registry, RegistryError


SCANNER_VERSION = "0.76.2"
FORMATS = (("json", "scan.json"), ("spdx-json", "sbom.spdx.json"))
FAILURES = (OSError, ValueError, TypeError, KeyError, AttributeError,
            RegistryError, subprocess.SubprocessError)


def _raw_file(path: Path) -> dict:
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError("Scanner output must be a regular file")
    if not path.exists():
        return {"present": False}
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"present": True, "bytes": path.stat().st_size, "sha256": checksum}


def scan_remote_formats(report: dict, *, image: str, platform: str, output: Path, trivy: str,
                        cache_dir: Path | None, skip_db_update: bool, runner) -> None:
    """Use one strict scanner contract for owned and external remote subjects."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("TRIVY_")}
    version = runner([trivy, "--version"], capture_output=True, text=True, timeout=30, env=environment)
    if version.returncode or not re.search(r"(?m)^Version: 0\.76\.2$", version.stdout):
        raise ValueError("Capture requires the pinned Trivy 0.76.2 scanner")
    report["scanner_version"] = SCANNER_VERSION
    configuration = output / "trivy-empty.yaml"
    with configuration.open("x") as stream:
        stream.write("{}\n")
    arguments = [trivy, "image", "--image-src", "remote", "--platform", platform,
                 "--scanners", "vuln", "--ignore-unfixed=false", "--ignorefile", os.devnull,
                 "--config", str(configuration), "--severity", "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL",
                 "--list-all-pkgs", "--exit-code", "0"]
    if cache_dir is not None:
        arguments += ["--cache-dir", str(cache_dir)]
    if skip_db_update:
        arguments += ["--skip-db-update", "--skip-java-db-update"]
    for format_name, filename in FORMATS:
        entry = {"format": format_name, "exit_code": None}
        try:
            scanned = runner([*arguments, "--format", format_name, "--output", str(output / filename), image],
                             capture_output=True, text=True, timeout=360, env=environment)
            entry["exit_code"] = scanned.returncode
        except FAILURES as error:
            entry["error"] = type(error).__name__
        entry["output"] = _raw_file(output / filename)
        report["formats"].append(entry)


def capture(*, image: str, platform: str, output: Path, trivy: str = "trivy",
            cache_dir: Path | None = None, skip_db_update: bool = False,
            registry=None, runner=subprocess.run) -> dict:
    if output.is_symlink():
        raise ValueError("Evidence output cannot be a symbolic link")
    output.mkdir(parents=True, exist_ok=True)
    reserved = ("scan.json", "sbom.spdx.json", "capture.json", "trivy-empty.yaml")
    if any((output / name).exists() or (output / name).is_symlink() for name in reserved):
        raise ValueError("Existing capture evidence cannot be reused or replaced")
    report = {"schema_version": 1, "passed": False, "image": None, "platform": None,
              "vulnerability_policy_evaluated": False, "formats": [],
              "scope": "Complete immutable-platform evidence capture; vulnerability policy is a separate gate."}
    try:
        match = IMAGE.fullmatch(image)
        if match is None or platform not in PLATFORMS:
            raise ValueError("An exact first-party platform digest is required")
        report.update(image=image, platform=platform)
        registry = registry or Registry()
        subject = registry.platform_subject(match.group(1), image.rsplit("@", 1)[1], platform)
        if (not isinstance(subject, dict) or subject.get("image") != image
                or subject.get("platform") != platform or subject.get("component") != match.group(1)
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", subject.get("config_digest", ""))):
            raise ValueError("Registry subject does not bind the requested platform")
        report["subject"] = subject
        scan_remote_formats(report, image=image, platform=platform, output=output, trivy=trivy,
                            cache_dir=cache_dir, skip_db_update=skip_db_update, runner=runner)
        if any(entry["exit_code"] != 0 or not entry["output"]["present"] for entry in report["formats"]):
            raise ValueError("A scanner command failed or omitted its output")
        scan, sbom = load_json(output / "scan.json"), load_json(output / "sbom.spdx.json")
        assessed = inventory(scan, sbom, {"schema_version": 1, "exceptions": []},
                             image=image, platform=platform, today=date.today())
        metadata = scan["Metadata"]
        labels = metadata["ImageConfig"]["config"]["Labels"]
        if (metadata.get("ImageID") != subject["config_digest"]
                or labels.get("org.opencontainers.image.version") != subject.get("app_version")
                or labels.get("org.opencontainers.image.revision") != subject.get("vcs_ref")):
            raise ValueError("Scanner configuration differs from the verified registry subject")
        report.update(passed=True, counts=assessed["counts"], package_count=assessed["sbom"]["package_count"])
    except FAILURES as error:
        report.update(error=type(error).__name__,
                      error_detail="Image evidence capture/identity validation failed; raw responses withheld")
    with (output / "capture.json").open("x") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--platform", choices=sorted(PLATFORMS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trivy", default="trivy")
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--skip-db-update", action="store_true")
    args = parser.parse_args()
    try:
        report = capture(**vars(args))
    except FAILURES as error:
        parser.exit(2, f"Image evidence capture failed: {type(error).__name__}; responses withheld\n")
    print("Complete image evidence capture: " + ("passed" if report["passed"] else "FAILED"))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
