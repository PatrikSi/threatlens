"""Read-only qualification and complete pre-write recovery snapshot."""
from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path

try:
    from .external_redis import CONFIG, retained_dependency
    from .image_inventory import inventory, load_json
    from .image_registry import COMPONENTS, DIGEST, repository
except ImportError:
    from external_redis import CONFIG, retained_dependency
    from image_inventory import inventory, load_json
    from image_registry import COMPONENTS, DIGEST, repository

PLATFORMS = ("linux/amd64", "linux/arm64")


def index_sources(document: dict) -> dict[str, str]:
    rows = document.get("manifests")
    if not isinstance(rows, list) or len(rows) != 2:
        raise ValueError("A qualified index must contain exactly two platform manifests")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("platform"), dict):
            raise TypeError("Index contains malformed platform records")
        platform = row["platform"]
        name = platform.get("os", "") + "/" + platform.get("architecture", "")
        if name not in PLATFORMS or name in result or not DIGEST.fullmatch(row.get("digest", "")):
            raise ValueError("Index contains an unexpected, repeated or malformed platform")
        result[name] = row["digest"]
    return result


def verify_evidence(directory: Path, policy: Path, component: str, platform: str, digest: str) -> None:
    path = directory / f"image-security-{component}-{platform.replace('/', '-')}"
    scan, sbom = load_json(path / "scan.json"), load_json(path / "sbom.spdx.json")
    expected = inventory(scan, sbom, load_json(policy), image=repository(component) + "@" + digest,
                         platform=platform, today=date.today())
    recorded = load_json(path / "inventory.json")
    hashes = {name: hashlib.sha256(source.read_bytes()).hexdigest() for name, source in (
        ("scan", path / "scan.json"), ("sbom", path / "sbom.spdx.json"), ("policy", policy))}
    if (expected["blocking_findings"] or recorded.get("subject") != expected["subject"]
            or recorded.get("blocking_findings") != 0 or recorded.get("inputs_sha256") != hashes):
        raise ValueError("Promotion evidence is missing, mismatched or still blocking")


def prepare(*, digests: Path, evidence: Path, policy: Path, commit: str, version: str,
            ref_type: str, ref_name: str, registry, evidence_verifier=verify_evidence,
            runtime_config: Path = CONFIG) -> dict:
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("An exact source commit and numeric version are required")
    if (ref_type, ref_name) not in {("branch", "main"), ("tag", "v" + version)}:
        raise ValueError("Only the qualified main branch or matching release tag may be promoted")
    expected_files = {f"{name}-{platform.replace('/', '-')}.txt" for name in COMPONENTS for platform in PLATFORMS}
    if {path.name for path in digests.glob("*.txt")} != expected_files:
        raise ValueError("Promotion requires exactly the six owned platform digests")
    aliases = ["main", "latest"] if ref_type == "branch" else [version.rsplit(".", 1)[0], "latest"]
    result = {"schema_version": 2, "commit": commit, "version": version,
              "ref_type": ref_type, "ref_name": ref_name, "aliases": aliases, "components": {},
              "policy_sha256": hashlib.sha256(policy.read_bytes()).hexdigest(),
              "external_dependencies": {"redis": retained_dependency(evidence, policy, runtime_config)}}
    for component in COMPONENTS:
        name, sources, hashes = repository(component), {}, {}
        for platform in PLATFORMS:
            digest = (digests / f"{component}-{platform.replace('/', '-')}.txt").read_text().strip()
            if not DIGEST.fullmatch(digest):
                raise ValueError("Malformed platform digest artifact")
            evidence_verifier(evidence, policy, component, platform, digest)
            subject = registry.platform_subject(component, digest, platform)
            if subject.get("app_version") != version or subject.get("vcs_ref") != commit:
                raise ValueError("Platform build identity differs from the release commit/version")
            sources[platform] = digest
            folder = evidence / f"image-security-{component}-{platform.replace('/', '-')}"
            hashes[platform] = {filename: hashlib.sha256((folder / filename).read_bytes()).hexdigest()
                                for filename in ("scan.json", "sbom.spdx.json", "inventory.json")}
        tags = ["sha-" + commit, "sha-" + commit[:7]] + ([ref_name, version] if ref_type == "tag" else [])
        immutable = {tag: registry.manifest(name, tag) for tag in tags}
        for current in immutable.values():
            if current is not None and index_sources(current["document"]) != sources:
                raise ValueError("An immutable tag already identifies different image bytes")
        if len({current["digest"] for current in immutable.values() if current}) > 1:
            raise ValueError("Existing immutable tag manifests disagree")
        previous = {}
        for alias in aliases:
            current = registry.manifest(name, alias)
            previous[alias] = current["digest"] if current else None
        result["components"][component] = {"image": name, "platforms": sources, "evidence_sha256": hashes,
            "immutable_before": {tag: value["digest"] if value else None for tag, value in immutable.items()},
            "desired_immutable_reference": name + ":sha-" + commit, "previous_aliases": previous}
    return result
