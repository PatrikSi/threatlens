#!/usr/bin/env python3
"""Export and verify the actual first-party image source/notice bundle."""
from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
from pathlib import Path

from security.image_inventory import COMPONENTS, IMAGE, LOCAL_IMAGE
from verify_infrastructure_artifacts import verify


def export(*, image: str, component: str, platform: str, version: str, revision: str,
           output: Path, source: Path = Path("docker/infrastructure"),
           runner=subprocess.run, verifier=verify) -> dict:
    match = IMAGE.fullmatch(image) or LOCAL_IMAGE.fullmatch(image)
    if (component != "postgres" or match is None or match.group(1) != component
            or platform not in {"linux/amd64", "linux/arm64"}
            or not re.fullmatch(r"[a-f0-9]{40}", revision)):
        raise ValueError("An exact first-party infrastructure image identity is required")
    output.mkdir(parents=True, exist_ok=False)
    nonce = secrets.token_hex(12)
    name = "threatlens-materials-" + nonce
    owner = "io.threatlens.material-export=" + nonce
    report = {"passed": False, "component": component, "image": image, "platform": platform,
              "revision": revision, "legal_clearance": False, "cleanup_verified": False}

    def command(arguments, timeout=120):
        result = runner(["docker", *arguments], capture_output=True, text=True, timeout=timeout)
        if result.returncode:
            raise RuntimeError("Docker material export failed; response withheld")
        return result.stdout

    try:
        if "@" in image:
            command(["pull", "--platform", platform, image], 300)
        inspected = json.loads(command(["image", "inspect", image]))
        if not isinstance(inspected, list) or len(inspected) != 1:
            raise ValueError("Image inspection is ambiguous")
        record = inspected[0]
        labels = record.get("Config", {}).get("Labels", {})
        coverage = json.loads((source / "postgres-source-coverage.json").read_text())
        if (record.get("Os") + "/" + record.get("Architecture") != platform
                or labels.get("org.opencontainers.image.title") != COMPONENTS[component]
                or labels.get("io.threatlens.component") != component
                or labels.get("org.opencontainers.image.version") != version
                or labels.get("org.opencontainers.image.revision") != revision
                or labels.get("io.threatlens.source-materials") != coverage["source_asset_url"]):
            raise ValueError("Image labels/configuration differ from the requested build")
        report["image_id"] = record["Id"]
        command(["create", "--name", name, "--label", owner, "--platform", platform,
                 "--entrypoint", "/bin/true", record["Id"]])
        created = json.loads(command(["container", "inspect", name]))
        if (len(created) != 1 or created[0].get("Image") != record["Id"]
                or created[0].get("Config", {}).get("Labels", {}).get("io.threatlens.material-export") != nonce):
            raise ValueError("Export container does not match the observed image ID/ownership")
        bundle = output / "materials"
        bundle.mkdir()
        command(["cp", name + ":/usr/share/doc/threatlens-infrastructure/.", str(bundle)])
        assessed = verifier(bundle, source=source, component=component, version=version)
        if json.loads((bundle / "metadata.json").read_text()).get("vcs_ref") != revision:
            raise ValueError("Material provenance belongs to another source revision")
        report.update(passed=True, verified_files=assessed["verified_files"],
                      scope="Image material export only; no server or foreign-architecture execution claim")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        report["error"] = type(error).__name__
        report["error_detail"] = "Source/material identity verification failed; responses withheld"
    finally:
        try:
            identities = command(["ps", "-aq", "--no-trunc", "--filter", "label=" + owner]).split()
            if any(not re.fullmatch(r"[a-f0-9]{64}", identity) for identity in identities):
                raise ValueError("Invalid owned export-container inventory")
            if identities:
                command(["rm", "-fv", *identities])
            remaining = command(["ps", "-aq", "--no-trunc", "--filter", "label=" + owner])
            report["cleanup_verified"] = not remaining.strip()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            report["cleanup_verified"] = False
        report["passed"] = report["passed"] and report["cleanup_verified"]
        (output / "export.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("image", "component", "platform", "version", "revision"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=Path("docker/infrastructure"))
    args = parser.parse_args()
    report = export(**vars(args))
    print(json.dumps(report))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
