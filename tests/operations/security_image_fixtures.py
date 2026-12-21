"""Synthetic immutable-image records for security release control tests."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from security import image_inventory
from security.external_redis import resolve_documents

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


def upstream_records(platform: str, image: str, identity: str) -> tuple[dict, dict]:
    scan = {"ArtifactName": image, "ArtifactType": "container_image", "Metadata": {
        "ImageID": identity, "RepoDigests": [image], "ImageConfig": {
            "os": "linux", "architecture": platform.split("/")[1], "config": {"Labels": {}}}}, "Results": []}
    locator = f"pkg:oci/redis@{identity}?arch={platform.split('/')[1]}&repository_url=docker.io/library/redis"
    sbom = {"spdxVersion": "SPDX-2.3", "name": image, "packages": [
        {"name": image, "externalRefs": [{"referenceType": "purl", "referenceLocator": locator}]},
        {"name": "synthetic-vendor-package"},
    ]}
    return scan, sbom


def write_vendor_set(root: Path, evidence: Path, policy: Path) -> Path:
    manifests = {}
    for platform in ("linux/amd64", "linux/arm64"):
        manifests[platform] = json.dumps({"schemaVersion": 2,
            "config": {"digest": digest("vendor-config-" + platform)}, "layers": []}).encode()
    platforms = {platform: "sha256:" + hashlib.sha256(raw).hexdigest() for platform, raw in manifests.items()}
    index = json.dumps({"schemaVersion": 2, "manifests": [
        {"digest": value, "platform": {"os": "linux", "architecture": platform.split("/")[1]}}
        for platform, value in platforms.items()]}).encode()
    record = {"image": "docker.io/library/redis:7.4.12-bookworm@sha256:" + hashlib.sha256(index).hexdigest(),
              "repository": "docker.io/library/redis", "server_version": "7.4.12", "platforms": platforms}
    config = root / "runtime-images.json"
    config.write_text(json.dumps({"schema_version": 1, "external_dependencies": {"redis": record}}))
    for platform in platforms:
        resolution = resolve_documents(record, platform, index, manifests[platform])
        folder = evidence / f"upstream-redis-{platform.replace('/', '-')}"
        folder.mkdir(parents=True)
        (folder / "upstream-index.json").write_bytes(index)
        (folder / "upstream-manifest.json").write_bytes(manifests[platform])
        (folder / "upstream-subject.json").write_text(json.dumps(resolution.subject))
        scan, sbom = upstream_records(platform, resolution.subject["image"], resolution.subject["config_digest"])
        (folder / "scan.json").write_text(json.dumps(scan))
        (folder / "sbom.spdx.json").write_text(json.dumps(sbom))
        assessed = image_inventory.inventory(scan, sbom, json.loads(policy.read_text()), image=resolution.subject["image"],
                                             platform=platform, today=date.today(), upstream_component="redis")
        assessed["inputs_sha256"] = {key: hashlib.sha256(path.read_bytes()).hexdigest()
                                     for key, path in (("scan", folder / "scan.json"),
                                                       ("sbom", folder / "sbom.spdx.json"), ("policy", policy))}
        (folder / "inventory.json").write_text(json.dumps(assessed))
    return config


class VendorRegistryFixture:
    def __init__(self, evidence: Path):
        self.evidence = evidence

    def resolve(self, record, platform):
        folder = self.evidence / f"upstream-redis-{platform.replace('/', '-')}"
        return resolve_documents(record, platform, (folder / "upstream-index.json").read_bytes(),
                                 (folder / "upstream-manifest.json").read_bytes())


def write_set(root: Path) -> tuple[Path, Path, Path, dict]:
    digests, evidence = root / "digests", root / "evidence"
    digests.mkdir()
    evidence.mkdir()
    policy = root / "policy.json"
    policy.write_text(json.dumps({"schema_version": 1, "exceptions": []}))
    write_vendor_set(root, evidence, policy)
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
