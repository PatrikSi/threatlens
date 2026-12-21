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
COMPONENTS = {
    "backend": "ThreatLens Backend", "web": "ThreatLens Web",
    "postgres": "ThreatLens PostgreSQL",
}
INFRASTRUCTURE = {"postgres"}
UPSTREAM_COMPONENTS = {"postgres", "redis"}
IMAGE = re.compile(r"ghcr\.io/patriksi/threatlens-(backend|web|postgres)@sha256:[0-9a-f]{64}\Z")
UPSTREAM_IMAGE = re.compile(r"docker\.io/library/(postgres|redis)@sha256:[0-9a-f]{64}\Z")
LOCAL_IMAGE = re.compile(r"threatlens-(backend|web|postgres):[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")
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
        if row.get("image_component") not in set(COMPONENTS) | {"upstream-postgres", "upstream-redis"}:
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


def _repository_aliases(repository: str) -> set[str]:
    if repository.startswith("docker.io/library/"):
        name = repository.rsplit("/", 1)[-1]
        return {repository, f"index.docker.io/library/{name}", f"library/{name}", name}
    return {repository}


def _purl_identity(locator: object, *, digests: set[str], architecture: str,
                   name: str, repository: str | None) -> bool:
    if not isinstance(locator, str) or not locator.startswith("pkg:oci/"):
        return False
    parsed = urlsplit(locator)
    package, separator, digest = unquote(parsed.path).rpartition("@")
    qualifiers = parse_qs(parsed.query)
    if (separator != "@" or package != f"oci/{name}" or digest not in digests
            or qualifiers.get("arch") != [architecture]):
        return False
    return repository is None or any(qualifiers.get("repository_url") == [alias]
                                     for alias in _repository_aliases(repository))


def _spdx_identity(packages: list, image: str, *, name: str, digests: set[str], architecture: str,
                   repository: str | None) -> bool:
    for package in packages:
        if not isinstance(package, dict) or package.get("name") != image:
            continue
        for reference in package.get("externalRefs", []):
            if not isinstance(reference, dict) or reference.get("referenceType") != "purl":
                continue
            if _purl_identity(reference.get("referenceLocator"), digests=digests,
                              architecture=architecture, name=name, repository=repository):
                return True
    return False


def _native_spdx_identity(packages: list, image: str, scan: dict) -> bool:
    """Bind Trivy's native Docker SPDX form to the inspected configuration/layers.

    Some native Docker exports omit an OCI PURL. This alternative is restricted
    to local ImageID qualification; registry and upstream subjects still need
    the repository/platform PURL. A conflicting OCI reference cannot fall back.
    """
    roots = [package for package in packages if package.get("name") == image]
    if (len(roots) != 1 or roots[0].get("primaryPackagePurpose") != "CONTAINER"
            or not isinstance(roots[0].get("SPDXID"), str)
            or not roots[0]["SPDXID"].startswith("SPDXRef-ContainerImage-")):
        return False
    references = roots[0].get("externalRefs", [])
    if not isinstance(references, list) or any(
        not isinstance(row, dict) or str(row.get("referenceLocator", "")).startswith("pkg:oci/")
        for row in references
    ):
        return False
    annotations = roots[0].get("annotations")
    if not isinstance(annotations, list) or not all(isinstance(row, dict) for row in annotations):
        return False
    identity_annotations = [row for row in annotations if isinstance(row.get("comment"), str)
                            and row["comment"].startswith(("ImageID:", "DiffID:"))]
    if any(row.get("annotator") != "Tool: trivy-0.76.2" or row.get("annotationType") != "OTHER"
           or not row["comment"].startswith(("ImageID: ", "DiffID: ")) for row in identity_annotations):
        return False
    comments = [row["comment"] for row in identity_annotations]
    metadata = scan["Metadata"]
    identity = metadata["ImageID"]
    image_ids = [value for value in comments if isinstance(value, str) and value.startswith("ImageID:")]
    if image_ids != ["ImageID: " + identity]:
        return False
    layers = metadata.get("DiffIDs")
    rootfs = metadata["ImageConfig"].get("rootfs")
    if (not isinstance(layers, list) or not layers or not all(isinstance(value, str) and IMAGE_ID.fullmatch(value) for value in layers)
            or not isinstance(rootfs, dict) or rootfs.get("type") != "layers" or rootfs.get("diff_ids") != layers):
        return False
    recorded = [value.removeprefix("DiffID: ") for value in comments
                if isinstance(value, str) and value.startswith("DiffID: ")]
    return Counter(recorded) == Counter(layers)


def _image_identity(image: str, local_image_id: str | None, upstream_component: str | None) -> tuple[str, str | None, dict]:
    """Resolve the allowed subject mode before accepting scanner evidence."""
    repository = None
    if local_image_id is None:
        match = UPSTREAM_IMAGE.fullmatch(image) if upstream_component is not None else IMAGE.fullmatch(image)
        if match is None or (upstream_component is not None and upstream_component != match.group(1)):
            raise ValueError("An exact matching first-party or explicitly selected upstream platform digest is required")
        image_component = match.group(1)
        repository = image.rsplit("@", 1)[0]
        kind = ("upstream_platform_digest" if upstream_component is not None else
                "first_party_infrastructure_platform_digest" if image_component in INFRASTRUCTURE else
                "registry_platform_digest")
        identity = {"kind": kind, "digest": image.rsplit("@", 1)[1]}
    else:
        local = LOCAL_IMAGE.fullmatch(image)
        if upstream_component is not None or local is None or not IMAGE_ID.fullmatch(local_image_id):
            raise ValueError("Local qualification requires a ThreatLens local tag and Docker image ID")
        image_component = local.group(1)
        identity = {"kind": ("first_party_infrastructure_docker_image_id" if image_component in INFRASTRUCTURE
                             else "docker_image_id"), "image_id": local_image_id}
    return image_component, repository, identity


def _scan_identity(scan: dict, *, image: str, platform: str, image_component: str,
                   repository: str | None, identity: dict, local_image_id: str | None,
                   upstream_component: str | None) -> tuple[str, set[str]]:
    """Bind scanner configuration and artifact identity to the selected platform."""
    if platform not in PLATFORMS:
        raise ValueError("Unsupported image platform")
    metadata = scan.get("Metadata")
    image_config = metadata.get("ImageConfig") if isinstance(metadata, dict) else None
    if not isinstance(image_config, dict) or (
        image_config.get("os"), image_config.get("architecture")
    ) != tuple(platform.split("/", 1)):
        raise ValueError("Scan image configuration does not match the requested platform")
    configuration = image_config.get("config", {})
    labels = configuration.get("Labels", {}) if isinstance(configuration, dict) else {}
    if upstream_component is None:
        if (not isinstance(labels, dict)
                or labels.get("org.opencontainers.image.title") != COMPONENTS[image_component]
                or image_component in INFRASTRUCTURE and labels.get("io.threatlens.component") != image_component):
            raise ValueError("Scan does not identify the requested first-party image component")
    elif isinstance(labels, dict) and (labels.get("io.threatlens.component")
            or str(labels.get("org.opencontainers.image.title", "")).startswith("ThreatLens ")):
        raise ValueError("A first-party image cannot be relabeled as an upstream vendor subject")
    if local_image_id is not None:
        if metadata.get("ImageID") != local_image_id:
            raise ValueError("Local scan does not match the independently inspected Docker image")
        sbom_digests = {local_image_id}
    else:
        aliases = {alias + "@" + identity["digest"] for alias in _repository_aliases(repository)}
        if not isinstance(metadata.get("RepoDigests"), list) or not aliases.intersection(metadata["RepoDigests"]):
            raise ValueError("Scan registry digest metadata does not bind the requested subject")
        sbom_digests = {identity["digest"]}
        if isinstance(metadata.get("ImageID"), str) and IMAGE_ID.fullmatch(metadata["ImageID"]):
            # Trivy OCI PURLs may name the image configuration ID rather than the
            # registry manifest. The same scan must bind that ID to RepoDigests.
            sbom_digests.add(metadata["ImageID"])
    artifact_subject = scan.get("ArtifactName")
    allowed_subjects = {image, local_image_id} if local_image_id is not None else {image}
    if artifact_subject not in allowed_subjects or scan.get("ArtifactType") != "container_image":
        raise ValueError("Scan subject does not match the requested immutable image")
    if "Results" not in scan:
        raise ValueError("Scan results are missing; scanner failures are not clean results")
    if not isinstance(scan["Results"], list):
        raise TypeError("Scan results must be a list")
    return artifact_subject, sbom_digests


def _sbom_inventory(sbom: dict, *, image: str, artifact_subject: str, platform: str,
                    repository: str | None, sbom_digests: set[str], native_scan: dict | None = None) -> dict:
    """Verify the root image linkage and retain its complete package inventory."""
    if isinstance(sbom.get("spdxVersion"), str) and sbom["spdxVersion"].startswith("SPDX-"):
        if sbom.get("name") != artifact_subject:
            raise ValueError("SPDX subject does not match the requested immutable image")
        packages = sbom.get("packages")
        sbom_format = sbom["spdxVersion"]
    elif sbom.get("bomFormat") == "CycloneDX":
        metadata = sbom.get("metadata")
        if not isinstance(metadata, dict) or not isinstance(metadata.get("component"), dict):
            raise TypeError("CycloneDX metadata must describe its image subject")
        component = metadata["component"]
        if not (component.get("name") == artifact_subject or (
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
    if sbom_format.startswith("SPDX-"):
        if not (_spdx_identity(packages, artifact_subject,
                              name=image.split("@", 1)[0].split(":", 1)[0].rsplit("/", 1)[-1], digests=sbom_digests,
                              architecture=platform.split("/", 1)[1], repository=repository)
                or native_scan is not None and _native_spdx_identity(packages, artifact_subject, native_scan)):
            raise ValueError("SPDX root package does not bind the image identity/platform/repository")
    elif not _purl_identity(component.get("purl"), digests=sbom_digests,
                            architecture=platform.split("/", 1)[1],
                            name=image.split("@", 1)[0].rsplit("/", 1)[-1], repository=repository):
        raise ValueError("CycloneDX root component does not bind the image identity/platform/repository")
    return {"format": sbom_format, "package_count": len(packages)}


def _assess_findings(scan: dict, reviewed: dict, *, image_component: str,
                     platform: str, upstream_component: str | None) -> list[dict]:
    """Apply exact scoped dispositions without dropping raw findings."""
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
            policy_component = f"upstream-{image_component}" if upstream_component is not None else image_component
            key = (policy_component, platform, target, *(vulnerability[field] for field in fields))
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
    return findings


def inventory(scan: dict, sbom: dict, policy: dict, *, image: str, platform: str, today: date,
              local_image_id: str | None = None, upstream_component: str | None = None) -> dict:
    image_component, repository, identity = _image_identity(image, local_image_id, upstream_component)
    artifact_subject, sbom_digests = _scan_identity(scan, image=image, platform=platform,
        image_component=image_component, repository=repository, identity=identity,
        local_image_id=local_image_id, upstream_component=upstream_component)
    sbom_summary = _sbom_inventory(sbom, image=image, artifact_subject=artifact_subject,
        platform=platform, repository=repository, sbom_digests=sbom_digests,
        native_scan=scan if local_image_id is not None else None)
    reviewed = exceptions(policy, today)
    findings = _assess_findings(scan, reviewed, image_component=image_component,
        platform=platform, upstream_component=upstream_component)
    return {
        "schema_version": 1, "assessed": today.isoformat(),
        "subject": {"image": image, "scan_subject": artifact_subject, **identity,
                    "platform": platform, "component": image_component},
        "sbom": sbom_summary,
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
    parser.add_argument("--upstream-component", choices=sorted(UPSTREAM_COMPONENTS),
                        help="Explicit advisory inventory of a real docker.io/library vendor subject; never attests our build")
    parser.add_argument("--require-triage", action="store_true")
    args = parser.parse_args()
    try:
        result = inventory(load_json(args.scan), load_json(args.sbom), load_json(args.policy),
                           image=args.image, platform=args.platform, today=date.today(),
                           local_image_id=args.local_image_id, upstream_component=args.upstream_component)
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
