#!/usr/bin/env python3
"""Capture and gate the canonical official Redis dependency without publishing it."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from datetime import date
from pathlib import Path

try:
    from .capture_image_evidence import FAILURES, scan_remote_formats
    from .external_redis import CONFIG, PLATFORMS, UpstreamRegistry, bind_local_image, dependency, resolve_documents, retained_subject
    from .image_inventory import inventory, load_json
except ImportError:
    from capture_image_evidence import FAILURES, scan_remote_formats
    from external_redis import CONFIG, PLATFORMS, UpstreamRegistry, bind_local_image, dependency, resolve_documents, retained_subject
    from image_inventory import inventory, load_json


def _assess(output: Path, policy: Path, subject: dict) -> dict:
    scan, sbom = load_json(output / "scan.json"), load_json(output / "sbom.spdx.json")
    if scan["Metadata"].get("ImageID") != subject["config_digest"]:
        raise ValueError("Upstream scan does not match the independently resolved configuration")
    result = inventory(scan, sbom, load_json(policy), image=subject["image"], platform=subject["platform"],
                       today=date.today(), upstream_component="redis")
    result["inputs_sha256"] = {key: hashlib.sha256(path.read_bytes()).hexdigest()
                               for key, path in (("scan", output / "scan.json"),
                                                 ("sbom", output / "sbom.spdx.json"), ("policy", policy))}
    with (output / "inventory.json").open("x") as stream:
        stream.write(json.dumps(result, indent=2) + "\n")
    return result


def capture(*, platform: str, output: Path, policy: Path, config: Path = CONFIG, trivy: str = "trivy",
            cache_dir: Path | None = None, skip_db_update: bool = False,
            registry=None, runner=subprocess.run, local_inspection: dict | None = None,
            require_triage: bool = False) -> dict:
    if output.is_symlink():
        raise ValueError("Upstream evidence output cannot be a symbolic link")
    output.mkdir(parents=True, exist_ok=True)
    reserved = ("scan.json", "sbom.spdx.json", "inventory.json", "capture.json", "trivy-empty.yaml",
                "upstream-index.json", "upstream-manifest.json", "upstream-subject.json")
    if any((output / name).exists() or (output / name).is_symlink() for name in reserved):
        raise ValueError("Existing upstream evidence cannot be reused or replaced")
    report = {"schema_version": 1, "passed": False, "capture_passed": False,
              "vulnerability_policy_evaluated": False, "formats": [], "subject": None,
              "scope": "Official vendor-owned Redis dependency; no project build, push or attestation."}
    try:
        record = dependency(config)
        resolved = (registry or UpstreamRegistry()).resolve(record, platform)
        if resolved.subject != resolve_documents(record, platform, resolved.index, resolved.manifest).subject:
            raise ValueError("Resolved upstream receipt does not match canonical manifest bytes")
        report["subject"] = resolved.subject
        if local_inspection is not None:
            report["local_binding"] = bind_local_image(local_inspection, resolved.subject)
        for name, data in (("upstream-index.json", resolved.index), ("upstream-manifest.json", resolved.manifest),
                           ("upstream-subject.json", (json.dumps(resolved.subject, indent=2) + "\n").encode())):
            with (output / name).open("xb") as stream:
                stream.write(data)
        scan_remote_formats(report, image=resolved.subject["image"], platform=platform, output=output,
                            trivy=trivy, cache_dir=cache_dir, skip_db_update=skip_db_update, runner=runner)
        if any(row["exit_code"] != 0 or not row["output"]["present"] for row in report["formats"]):
            raise ValueError("Upstream scanner failed or omitted an artifact")
        assessed = _assess(output, policy, resolved.subject)
        report.update(capture_passed=True, vulnerability_policy_evaluated=True,
                      passed=assessed["blocking_findings"] == 0 and (not require_triage or assessed["unreviewed_findings"] == 0),
                      blocking_findings=assessed["blocking_findings"], unreviewed_findings=assessed["unreviewed_findings"],
                      counts=assessed["counts"], package_count=assessed["sbom"]["package_count"])
    except FAILURES as error:
        report.update(error=type(error).__name__,
                      error_detail="Upstream identity/capture validation failed; raw responses withheld")
    with (output / "capture.json").open("x") as stream:
        stream.write(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", required=True, choices=PLATFORMS)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--policy", type=Path, default=Path("config/security/vulnerability-exceptions.json"))
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--trivy", default="trivy")
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--skip-db-update", action="store_true")
    parser.add_argument("--require-triage", action="store_true")
    parser.add_argument("--verify-only", action="store_true", help="Revalidate retained evidence; do not scan or overwrite it")
    args = parser.parse_args()
    try:
        if args.verify_only:
            validated = retained_subject(args.output, args.policy, args.platform, args.config)
            report = {"passed": not args.require_triage or validated["unreviewed_findings"] == 0, **validated}
        else:
            values = vars(args).copy()
            values.pop("verify_only")
            report = capture(**values)
    except FAILURES as error:
        parser.exit(2, f"Upstream Redis capture failed: {type(error).__name__}; responses withheld\n")
    if report["passed"] and (destination := os.environ.get("GITHUB_OUTPUT")):
        with open(destination, "a") as stream:
            stream.write("image=" + report["subject"]["image"] + "\n")
    print("Official Redis dependency inventory: " + ("passed" if report["passed"] else "FAILED"))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
