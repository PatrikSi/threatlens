"""Synthetic immutable-image records for security release control tests."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from security import image_inventory

COMMIT = "a" * 40
VERSION = "2.3.0"


def digest(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def records(component: str, platform: str, image: str, identity: str) -> tuple[dict, dict]:
    name = "threatlens-" + component
    labels = {"org.opencontainers.image.title": image_inventory.COMPONENTS[component],
              "org.opencontainers.image.version": VERSION, "org.opencontainers.image.revision": COMMIT}
    if component in {"postgres", "redis"}:
        labels["io.threatlens.component"] = component
    scan = {"ArtifactName": image, "ArtifactType": "container_image", "Metadata": {
        "ImageID": identity, "RepoDigests": [image], "ImageConfig": {
            "os": "linux", "architecture": platform.split("/")[1], "config": {"Labels": labels}}},
        "Results": []}
    repository = "ghcr.io/patriksi/" + name
    locator = f"pkg:oci/{name}@{identity}?arch={platform.split('/')[1]}&repository_url={repository}"
    sbom = {"spdxVersion": "SPDX-2.3", "name": image, "packages": [
        {"name": image, "externalRefs": [{"referenceType": "purl", "referenceLocator": locator}]},
        {"name": "synthetic-runtime-package"},
    ]}
    return scan, sbom


def write_set(root: Path) -> tuple[Path, Path, Path, dict]:
    digests, evidence = root / "digests", root / "evidence"
    digests.mkdir(); evidence.mkdir()
    policy = root / "policy.json"
    policy.write_text(json.dumps({"schema_version": 1, "exceptions": []}))
    sources = {}
    for component in image_inventory.COMPONENTS:
        sources[component] = {}
        for platform in ("linux/amd64", "linux/arm64"):
            identity = digest(component + platform)
            sources[component][platform] = identity
            image = f"ghcr.io/patriksi/threatlens-{component}@{identity}"
            folder = evidence / f"image-security-{component}-{platform.replace('/', '-')}"
            folder.mkdir()
            scan, sbom = records(component, platform, image, identity)
            (folder / "scan.json").write_text(json.dumps(scan))
            (folder / "sbom.spdx.json").write_text(json.dumps(sbom))
            assessed = image_inventory.inventory(scan, sbom, json.loads(policy.read_text()), image=image,
                                                 platform=platform, today=date.today())
            assessed["inputs_sha256"] = {key: hashlib.sha256(path.read_bytes()).hexdigest()
                                         for key, path in (("scan", folder / "scan.json"),
                                                           ("sbom", folder / "sbom.spdx.json"), ("policy", policy))}
            (folder / "inventory.json").write_text(json.dumps(assessed))
            (digests / f"{component}-{platform.replace('/', '-')}.txt").write_text(identity)
    return digests, evidence, policy, sources
