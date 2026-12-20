#!/usr/bin/env python3
"""Capture all four local first-party image inventories, including failed gates."""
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
    from .image_inventory import COMPONENTS, inventory, load_json
except ImportError:
    from image_inventory import COMPONENTS, inventory, load_json


def collect(*, tag: str, platform: str, output: Path, policy: Path, trivy: str = "trivy",
            cache_dir: Path | None = None, skip_db_update: bool = False, runner=subprocess.run) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", tag) or platform not in {"linux/amd64", "linux/arm64"}:
        raise ValueError("An explicit local image tag and supported platform are required")
    output.mkdir(parents=True, exist_ok=True)
    # Trivy configuration/ignore environment cannot weaken the explicit scan.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("TRIVY_")}
    version = runner([trivy, "--version"], capture_output=True, text=True, timeout=30, env=environment)
    if version.returncode or not re.search(r"(?m)^Version: 0\.76\.2$", version.stdout):
        raise ValueError("Inventory requires the pinned Trivy0.76.2 scanner")
    policy_data = load_json(policy)
    results = []
    for component in COMPONENTS:
        image = f"threatlens-{component}:{tag}"
        destination = output / component
        destination.mkdir(exist_ok=True)
        result = {"component": component, "image": image, "platform": platform, "passed": False}
        try:
            for name in ("scan.json", "sbom.spdx.json", "inventory.json"):
                if (destination / name).exists():
                    raise ValueError("Existing inventory evidence cannot be reused")
            inspected = runner(["docker", "image", "inspect", image], capture_output=True,
                               text=True, timeout=30, env=environment)
            if inspected.returncode:
                raise ValueError("Requested local image is missing")
            rows = json.loads(inspected.stdout)
            if not isinstance(rows, list) or len(rows) != 1:
                raise ValueError("Docker inspection did not identify exactly one image")
            record = rows[0]
            if record.get("Os") + "/" + record.get("Architecture") != platform:
                raise ValueError("Docker inspection identified another platform")
            result["image_id"] = record["Id"]
            configuration = destination / "trivy-empty.yaml"
            configuration.write_text("{}\n")
            arguments = [trivy, "image", "--image-src", "docker", "--scanners", "vuln",
                         "--ignore-unfixed=false", "--ignorefile", os.devnull,
                         "--config", str(configuration),
                         "--severity", "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL", "--list-all-pkgs"]
            if cache_dir is not None:
                arguments += ["--cache-dir", str(cache_dir)]
            if skip_db_update:
                arguments += ["--skip-db-update", "--skip-java-db-update"]
            for format_name, filename in (("json", "scan.json"), ("spdx-json", "sbom.spdx.json")):
                scanned = runner([*arguments, "--format", format_name, "--output", str(destination / filename), record["Id"]],
                                 capture_output=True, text=True, timeout=360, env=environment)
                if scanned.returncode:
                    raise ValueError("Scanner failed; response withheld")
            assessed = inventory(load_json(destination / "scan.json"), load_json(destination / "sbom.spdx.json"),
                                 policy_data, image=image, platform=platform, today=date.today(),
                                 local_image_id=record["Id"])
            assessed["inputs_sha256"] = {
                "scan": hashlib.sha256((destination / "scan.json").read_bytes()).hexdigest(),
                "sbom": hashlib.sha256((destination / "sbom.spdx.json").read_bytes()).hexdigest(),
                "policy": hashlib.sha256(policy.read_bytes()).hexdigest(),
            }
            (destination / "inventory.json").write_text(json.dumps(assessed, indent=2) + "\n")
            result.update(passed=assessed["blocking_findings"] == 0,
                          blocking_findings=assessed["blocking_findings"], counts=assessed["counts"])
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
            result["error"] = type(error).__name__
            result["error_detail"] = "Image inspection/scan/SBOM validation failed; raw responses withheld"
        results.append(result)
        (destination / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    summary = {"schema_version": 1, "passed": all(row["passed"] for row in results),
               "platform": platform, "components": results,
               "scope": "Actual local first-party images; not registry publication or another architecture."}
    (output / "qualification.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--platform", required=True, choices=("linux/amd64", "linux/arm64"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--policy", type=Path, default=Path("config/security/vulnerability-exceptions.json"))
    parser.add_argument("--trivy", default="trivy")
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--skip-db-update", action="store_true")
    args = parser.parse_args()
    try:
        result = collect(**vars(args))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "qualification.json").write_text(json.dumps({
            "schema_version": 1, "passed": False, "error": type(error).__name__,
            "error_detail": "Inventory setup failed; raw responses withheld",
        }, indent=2) + "\n")
        parser.exit(2, f"Four-family inventory failed: {type(error).__name__}; responses withheld\n")
    print(f"Four-family image inventory: {'passed' if result['passed'] else 'FAILED'}")
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
