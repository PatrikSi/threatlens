#!/usr/bin/env python3
"""Validate complete image scan/SBOM evidence and time-bounded dispositions."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
PLATFORMS = {"linux/amd64", "linux/arm64"}
IMAGE = re.compile(r"ghcr\.io/patriksi/threatlens-(?:backend|web)@sha256:[0-9a-f]{64}\Z")
LOCAL_IMAGE = re.compile(r"threatlens-(backend|web):[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
DISPOSITIONS = {"accepted_risk", "not_affected", "false_positive"}


def load_json(path: Path) -> dict:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise TypeError(f"Expected a JSON object in {path.name}")
    return value


def exceptions(policy: dict, today: date) -> dict[tuple, dict]:
    if policy.get("schema_version") != 1 or not isinstance(policy.get("exceptions"), list):
        raise ValueError("Invalid vulnerability exception policy")
    entries = {}
    for row in policy["exceptions"]:
        if not isinstance(row, dict):
            raise TypeError("Invalid exception entry")
        for field in ("id", "package", "installed_version", "target", "owner", "reviewer", "reason", "evidence"):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"Exception is missing {field}")
        if row.get("image_component") not in {"backend", "web"}:
            raise ValueError("Exception must specify its image component")
        if row.get("disposition") not in DISPOSITIONS:
            raise ValueError("Invalid exception disposition")
        expiry = date.fromisoformat(row.get("expires", ""))
        reviewed = date.fromisoformat(row.get("reviewed", ""))
        if reviewed > today or expiry < today or expiry < reviewed or (expiry - reviewed).days > 90:
            raise ValueError("Exception is expired, future-reviewed, or exceeds 90 days")
        platforms = row.get("platforms")
        if not isinstance(platforms, list) or not platforms or not set(platforms) <= PLATFORMS:
            raise ValueError("Exception must specify supported platforms")
        for platform in platforms:
            key = (row["image_component"], platform, row["target"], row["id"], row["package"], row["installed_version"])
            if key in entries:
                raise ValueError("Duplicate vulnerability exception")
            entries[key] = row
    return entries


def _local_sbom_identity(packages: list, image: str, image_id: str, architecture: str) -> bool:
    for package in packages:
        if not isinstance(package, dict) or package.get("name") != image:
            continue
        for reference in package.get("externalRefs", []):
            if not isinstance(reference, dict) or reference.get("referenceType") != "purl":
                continue
            locator = reference.get("referenceLocator")
            if not isinstance(locator, str) or not locator.startswith("pkg:oci/"):
                continue
            parsed = urlsplit(locator)
            if (unquote(parsed.path).rsplit("@", 1)[-1] == image_id
                    and parse_qs(parsed.query).get("arch") == [architecture]):
                return True
    return False


def inventory(scan: dict, sbom: dict, policy: dict, *, image: str, platform: str, today: date,
              local_image_id: str | None = None) -> dict:
    if local_image_id is None:
        if not IMAGE.fullmatch(image):
            raise ValueError("An exact ThreatLens platform image digest is required")
        image_component = image.split("threatlens-", 1)[1].split("@", 1)[0]
        identity = {"kind": "registry_platform_digest", "digest": image.rsplit("@", 1)[1]}
    else:
        local = LOCAL_IMAGE.fullmatch(image)
        if local is None or not IMAGE_ID.fullmatch(local_image_id):
            raise ValueError("Local qualification requires a ThreatLens local tag and Docker image ID")
        image_component = local.group(1)
        identity = {"kind": "docker_image_id", "image_id": local_image_id}
    if platform not in PLATFORMS:
        raise ValueError("Unsupported image platform")
    metadata = scan.get("Metadata")
    image_config = metadata.get("ImageConfig") if isinstance(metadata, dict) else None
    if not isinstance(image_config, dict) or (
        image_config.get("os"), image_config.get("architecture")
    ) != tuple(platform.split("/", 1)):
        raise ValueError("Scan image configuration does not match the requested platform")
    if local_image_id is not None:
        configuration = image_config.get("config", {})
        labels = configuration.get("Labels", {}) if isinstance(configuration, dict) else {}
        if (metadata.get("ImageID") != local_image_id
                or not isinstance(labels, dict)
                or labels.get("org.opencontainers.image.title") != f"ThreatLens {image_component.title()}"):
            raise ValueError("Local scan does not match the independently inspected Docker image")
    if scan.get("ArtifactName") != image or scan.get("ArtifactType") != "container_image":
        raise ValueError("Scan subject does not match the requested immutable image")
    if "Results" not in scan:
        raise ValueError("Scan results are missing; scanner failures are not clean results")
    if not isinstance(scan["Results"], list):
        raise TypeError("Scan results must be a list")
    if isinstance(sbom.get("spdxVersion"), str) and sbom["spdxVersion"].startswith("SPDX-"):
        if sbom.get("name") != image:
            raise ValueError("SPDX subject does not match the requested immutable image")
        packages = sbom.get("packages")
        sbom_format = sbom["spdxVersion"]
    elif sbom.get("bomFormat") == "CycloneDX":
        metadata = sbom.get("metadata")
        if not isinstance(metadata, dict) or not isinstance(metadata.get("component"), dict):
            raise TypeError("CycloneDX metadata must describe its image subject")
        component = metadata["component"]
        if not (component.get("name") == image or (
            component.get("name") == image.rsplit("@", 1)[0]
            and component.get("version") == image.rsplit("@", 1)[1]
        )):
            raise ValueError("CycloneDX subject does not match the requested immutable image")
        packages = sbom.get("components")
        sbom_format = f"CycloneDX-{sbom.get('specVersion', 'unknown')}"
    else:
        raise ValueError("Unsupported SBOM format")
    if not isinstance(packages, list) or not packages:
        raise ValueError("SBOM has no package inventory")
    if any(not isinstance(package, dict) or not package.get("name") for package in packages):
        raise ValueError("SBOM contains malformed package entries")
    if local_image_id is not None and (sbom_format != "SPDX-2.3" or not _local_sbom_identity(
        packages, image, local_image_id, platform.split("/", 1)[1]
    )):
        raise ValueError("Local SPDX root package does not bind the inspected Docker image ID/platform")
    reviewed = exceptions(policy, today)
    findings = []
    for result in scan["Results"]:
        if not isinstance(result, dict):
            raise TypeError("Malformed scan result")
        target = result.get("Target")
        if not isinstance(target, str) or not target.strip():
            raise ValueError("Scan result is missing its package target")
        vulnerabilities = result.get("Vulnerabilities", [])
        if vulnerabilities is None:
            vulnerabilities = []
        if not isinstance(vulnerabilities, list):
            raise TypeError("Malformed vulnerability inventory")
        for vulnerability in vulnerabilities:
            if not isinstance(vulnerability, dict):
                raise TypeError("Malformed vulnerability")
            severity = vulnerability.get("Severity")
            fields = ("VulnerabilityID", "PkgName", "InstalledVersion")
            if severity not in SEVERITIES or any(not vulnerability.get(field) for field in fields):
                raise ValueError("Vulnerability is missing identity or severity")
            key = (image_component, platform, target, *(vulnerability[field] for field in fields))
            disposition = reviewed.get(key)
            blocking = severity in {"HIGH", "CRITICAL"} and bool(vulnerability.get("FixedVersion"))
            if disposition and disposition["disposition"] in {"not_affected", "false_positive"}:
                blocking = False
            findings.append({
                "id": vulnerability["VulnerabilityID"], "package": vulnerability["PkgName"],
                "installed_version": vulnerability["InstalledVersion"],
                "fixed_version": vulnerability.get("FixedVersion", ""), "severity": severity,
                "target": result.get("Target", ""), "blocking": blocking,
                "status": vulnerability.get("Status", "unknown"),
                "disposition": disposition or None,
            })
    return {
        "schema_version": 1, "assessed": today.isoformat(),
        "subject": {"image": image, **identity, "platform": platform, "component": image_component},
        "sbom": {"format": sbom_format, "package_count": len(packages)},
        "counts": dict(sorted(Counter(row["severity"] for row in findings).items())),
        "findings": findings,
        "blocking_findings": sum(row["blocking"] for row in findings),
        "unreviewed_findings": sum(row["disposition"] is None for row in findings),
        "policy": "Fixable HIGH/CRITICAL block; all severities/unfixed findings are retained for triage.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("scan", "sbom", "policy", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--platform", choices=sorted(PLATFORMS), required=True)
    parser.add_argument("--local-image-id", help="Explicit local qualification only; obtain from docker image inspect")
    parser.add_argument("--require-triage", action="store_true")
    args = parser.parse_args()
    try:
        result = inventory(load_json(args.scan), load_json(args.sbom), load_json(args.policy),
                           image=args.image, platform=args.platform, today=date.today(),
                           local_image_id=args.local_image_id)
        result["inputs_sha256"] = {
            name: hashlib.sha256(getattr(args, name).read_bytes()).hexdigest()
            for name in ("scan", "sbom", "policy")
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n")
    except (OSError, ValueError, TypeError) as error:
        parser.exit(2, f"Image security evidence rejected: {error}\n")
    print(f"Image inventory: {len(result['findings'])} findings; "
          f"{result['blocking_findings']} blocking; {result['unreviewed_findings']} require triage")
    return int(bool(result["blocking_findings"] or (args.require_triage and result["unreviewed_findings"])))


if __name__ == "__main__":
    raise SystemExit(main())
