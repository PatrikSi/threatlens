#!/usr/bin/env python3
"""Capture three owned local images and the exact running external Redis identity."""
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
    from .capture_upstream_redis import capture as capture_redis
    from .external_redis import CONFIG, REPOSITORY, dependency
    from .image_inventory import COMPONENTS, inventory, load_json
except ImportError:
    from capture_upstream_redis import capture as capture_redis
    from external_redis import CONFIG, REPOSITORY, dependency
    from image_inventory import COMPONENTS, inventory, load_json


def _external_redis(*, platform: str, output: Path, policy: Path, trivy: str,
                    cache_dir: Path | None, skip_db_update: bool, runner,
                    runtime_config: Path, redis_image: str | None, vendor_registry) -> dict:
    destination = output / "redis"
    result = {"component": "redis", "platform": platform, "passed": False,
              "kind": "external_vendor_dependency"}
    try:
        if destination.is_symlink() or (destination / "qualification.json").is_symlink():
            raise ValueError("Upstream evidence cannot follow a directory symlink")
        destination.mkdir(exist_ok=True)
        record = dependency(runtime_config)
        image = redis_image or record["image"]
        if image not in {record["image"], REPOSITORY + "@" + record["platforms"][platform]}:
            raise ValueError("Running Redis reference must match its canonical vendor index/platform")
        result["image"] = image
        inspected = runner(["docker", "image", "inspect", image], capture_output=True, text=True, timeout=30)
        rows = json.loads(inspected.stdout)
        if (inspected.returncode or not isinstance(rows, list) or len(rows) != 1
                or rows[0].get("Os") + "/" + rows[0].get("Architecture") != platform):
            raise ValueError("Running vendor image identity/platform could not be established")
        result["image_id"] = rows[0]["Id"]
        captured = capture_redis(platform=platform, output=destination, policy=policy, config=runtime_config,
                                 trivy=trivy, cache_dir=cache_dir, skip_db_update=skip_db_update,
                                 registry=vendor_registry, runner=runner, local_inspection=rows[0])
        result.update({key: value for key, value in captured.items()
                       if key in {"passed", "blocking_findings", "counts", "subject", "local_binding", "error", "error_detail"}})
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        result.update(error=type(error).__name__, error_detail="Vendor identity/scan validation failed; responses withheld")
    if not destination.is_symlink() and not (destination / "qualification.json").is_symlink():
        (destination / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def collect(*, tag: str, platform: str, output: Path, policy: Path, trivy: str = "trivy",
            cache_dir: Path | None = None, skip_db_update: bool = False, runner=subprocess.run,
            runtime_config: Path = CONFIG, redis_image: str | None = None, vendor_registry=None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", tag) or platform not in {"linux/amd64", "linux/arm64"}:
        raise ValueError("An explicit local image tag and supported platform are required")
    if output.is_symlink() or (output / "qualification.json").is_symlink():
        raise ValueError("Inventory output cannot follow a directory symlink")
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
        result = {"component": component, "image": image, "platform": platform, "passed": False}
        if destination.is_symlink() or (destination / "qualification.json").is_symlink():
            result.update(error="ValueError", error_detail="Inventory output cannot follow a symlink")
            results.append(result)
            continue
        destination.mkdir(exist_ok=True)
        try:
            for name in ("scan.json", "sbom.spdx.json", "inventory.json", "trivy-empty.yaml"):
                if (destination / name).exists() or (destination / name).is_symlink():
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
    results.append(_external_redis(platform=platform, output=output, policy=policy, trivy=trivy,
                                  cache_dir=cache_dir, skip_db_update=skip_db_update, runner=runner,
                                  runtime_config=runtime_config, redis_image=redis_image, vendor_registry=vendor_registry))
    summary = {"schema_version": 1, "passed": all(row["passed"] for row in results),
               "platform": platform, "components": results,
               "scope": "Three local owned images plus canonical vendor Redis bound to its observed local configuration; not publication or another architecture."}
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
    parser.add_argument("--runtime-config", type=Path, default=CONFIG)
    parser.add_argument("--redis-image", help="Canonical vendor Redis index or this platform's exact leaf")
    args = parser.parse_args()
    try:
        result = collect(**vars(args))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        if not args.output.is_symlink() and not (args.output / "qualification.json").is_symlink():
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
