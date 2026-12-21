"""Read-only identity and retained-evidence contracts for official external Redis.

Docker Hub receives anonymous, repository-scoped read requests only. No project
registry credentials or tag-writing operations cross this boundary.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

try:
    from .image_inventory import inventory, load_json
    from .image_registry import ACCEPT, DIGEST, NoRedirect, RegistryError
except ImportError:
    from image_inventory import inventory, load_json
    from image_registry import ACCEPT, DIGEST, NoRedirect, RegistryError

CONFIG = Path(__file__).resolve().parents[2] / "config/runtime-images.json"
REPOSITORY = "docker.io/library/redis"
PLATFORMS = ("linux/amd64", "linux/arm64")
IMAGE = re.compile(r"docker\.io/library/redis:([0-9]+\.[0-9]+\.[0-9]+)-bookworm@(sha256:[a-f0-9]{64})\Z")
INDEX_MEDIA = {"application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json"}
MANIFEST_MEDIA = {"application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"}


def dependency(config: Path = CONFIG) -> dict:
    document = load_json(config)
    if document.get("schema_version") != 1 or set(document.get("external_dependencies", {})) != {"redis"}:
        raise ValueError("An explicit canonical external Redis dependency is required")
    record = document["external_dependencies"]["redis"]
    if not isinstance(record, dict) or set(record) != {"image", "repository", "server_version", "platforms"}:
        raise ValueError("Malformed canonical Redis identity")
    match = IMAGE.fullmatch(record.get("image", ""))
    if match is None or record.get("repository") != REPOSITORY or record.get("server_version") != match.group(1):
        raise ValueError("Redis must be the exact official Bookworm index and matching server version")
    platforms = record.get("platforms")
    if (not isinstance(platforms, dict) or set(platforms) != set(PLATFORMS)
            or any(not isinstance(value, str) or not DIGEST.fullmatch(value) for value in platforms.values())
            or len(set(platforms.values())) != len(PLATFORMS)):
        raise ValueError("Redis requires distinct exact AMD64 and ARM64 platform subjects")
    return record


def _document(raw: bytes, identity: str) -> dict:
    if hashlib.sha256(raw).hexdigest() != identity.removeprefix("sha256:"):
        raise RegistryError("Upstream manifest bytes do not match the immutable identity")
    document = json.loads(raw)
    if not isinstance(document, dict) or document.get("schemaVersion") != 2:
        raise RegistryError("Malformed upstream manifest")
    return document


@dataclass(frozen=True)
class Resolution:
    subject: dict
    index: bytes
    manifest: bytes


def _verified_subject_shape(subject: dict) -> None:
    if not isinstance(subject, dict):
        raise ValueError("An independently resolved canonical vendor subject is required")
    image = subject.get("index_image")
    match = IMAGE.fullmatch(image) if isinstance(image, str) else None
    digests = [subject.get(key) for key in ("index_digest", "platform_digest", "config_digest")]
    if (subject.get("repository") != REPOSITORY or subject.get("platform") not in PLATFORMS
            or any(not isinstance(value, str) or not DIGEST.fullmatch(value) for value in digests)
            or len(set(digests)) != 3 or match is None or match.group(2) != subject["index_digest"]
            or match.group(1) != subject.get("server_version")
            or subject.get("image") != REPOSITORY + "@" + subject["platform_digest"]):
        raise ValueError("An independently resolved canonical vendor subject is required")


def _descriptor_identity(descriptor: object, subject: dict) -> dict | None:
    if descriptor is None:
        return None
    if not isinstance(descriptor, dict):
        raise ValueError("Docker image descriptor is malformed")
    digest, media = descriptor.get("digest"), descriptor.get("mediaType")
    if not isinstance(media, str) or not ((digest == subject["index_digest"] and media in INDEX_MEDIA)
            or (digest == subject["platform_digest"] and media in MANIFEST_MEDIA)):
        raise ValueError("Docker descriptor does not bind the canonical vendor index/platform")
    return {"digest": digest, "media_type": media}


def bind_local_image(inspection: dict, subject: dict) -> dict:
    """Keep Docker's storage ID distinct from verified registry object identities.

    The subject comes from resolve_documents, not Docker's mutable tag metadata.
    Classic engines report the config ID. Containerd-backed engines may expose
    an index or platform-manifest ID, requiring descriptor and repository proof.
    """
    _verified_subject_shape(subject)
    if (not isinstance(inspection, dict) or (inspection.get("Os"), inspection.get("Architecture"))
            != tuple(subject["platform"].split("/"))):
        raise ValueError("Observed Docker image does not match the requested OS/architecture")
    identity = inspection.get("Id")
    known = {subject["config_digest"]: "config_digest", subject["platform_digest"]: "platform_manifest_digest",
             subject["index_digest"]: "index_digest"}
    if not isinstance(identity, str) or identity not in known:
        raise ValueError("Observed Docker storage ID is outside the canonical vendor object graph")
    descriptor = _descriptor_identity(inspection.get("Descriptor"), subject)
    aliases = {REPOSITORY, "index.docker.io/library/redis", "library/redis", "redis"}
    allowed = {alias + "@" + digest for alias in aliases
               for digest in (subject["index_digest"], subject["platform_digest"])}
    repositories = inspection.get("RepoDigests", [])
    if not isinstance(repositories, list) or not all(isinstance(value, str) for value in repositories):
        raise ValueError("Observed Docker repository digests are malformed")
    matched = sorted(allowed.intersection(repositories))
    if known[identity] != "config_digest":
        if descriptor is None or descriptor["digest"] != identity or not matched:
            raise ValueError("Index/platform Docker storage needs exact descriptor and canonical repository binding")
    elif repositories and not matched:
        raise ValueError("Docker repository metadata contradicts the canonical configuration")
    return {"docker_image_id": identity, "docker_identity_kind": known[identity],
            "observed_platform": subject["platform"], "descriptor": descriptor, "repository_bindings": matched,
            "registry_config_digest": subject["config_digest"], "registry_platform_digest": subject["platform_digest"],
            "registry_index_digest": subject["index_digest"]}


def resolve_documents(record: dict, platform: str, index_raw: bytes, manifest_raw: bytes) -> Resolution:
    if platform not in PLATFORMS:
        raise ValueError("Unsupported upstream platform")
    index_digest = record["image"].rsplit("@", 1)[1]
    index = _document(index_raw, index_digest)
    rows = index.get("manifests")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise RegistryError("Upstream index has malformed platform records")
    selected = [row for row in rows if isinstance(row.get("platform"), dict)
                and row["platform"].get("os") == platform.split("/")[0]
                and row["platform"].get("architecture") == platform.split("/")[1]]
    identity = record["platforms"][platform]
    if len(selected) != 1 or selected[0].get("digest") != identity:
        raise RegistryError("Upstream index does not bind the canonical unique platform subject")
    manifest = _document(manifest_raw, identity)
    configuration = manifest.get("config")
    if ("manifests" in manifest or not isinstance(configuration, dict)
            or not isinstance(configuration.get("digest"), str) or not DIGEST.fullmatch(configuration["digest"])):
        raise RegistryError("Upstream platform manifest has malformed configuration identity")
    subject = {"kind": "upstream_platform_digest", "component": "redis", "repository": REPOSITORY,
               "image": REPOSITORY + "@" + identity, "platform": platform,
               "index_image": record["image"], "index_digest": index_digest,
               "platform_digest": identity, "config_digest": configuration["digest"],
               "server_version": record["server_version"],
               "provenance": "Official Docker Hub library/redis; upstream-owned bytes, no ThreatLens attestation."}
    return Resolution(subject, index_raw, manifest_raw)


class UpstreamRegistry:
    """Anonymous Docker Hub manifest reader; never accepts write credentials."""

    def __init__(self, opener=None):
        self.opener, self.token = opener or build_opener(NoRedirect()), None

    def _read(self, request: Request, limit: int) -> bytes:
        with self.opener.open(request, timeout=30) as response:
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise RegistryError("Upstream response exceeds its byte budget")
            return raw

    def _authenticate(self, challenge: str) -> None:
        fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        scope = "repository:library/redis:pull"
        if (not challenge.startswith("Bearer ") or fields.get("realm") != "https://auth.docker.io/token"
                or fields.get("service") != "registry.docker.io" or fields.get("scope") not in {None, scope}):
            raise RegistryError("Unexpected upstream authentication authority/scope")
        request = Request("https://auth.docker.io/token?" + urlencode({"service": "registry.docker.io", "scope": scope}))
        document = json.loads(self._read(request, 65_536))
        token = document.get("token") if isinstance(document, dict) else None
        if not isinstance(token, str) or not token:
            raise RegistryError("Upstream did not issue a scoped read token")
        self.token = token

    def manifest(self, identity: str) -> bytes:
        if not isinstance(identity, str) or not DIGEST.fullmatch(identity):
            raise ValueError("Only immutable official Redis manifest reads are supported")
        for attempt in range(2):
            request = Request("https://registry-1.docker.io/v2/library/redis/manifests/" + identity,
                              headers={"Accept": ACCEPT})
            if self.token:
                request.add_header("Authorization", "Bearer " + self.token)
            try:
                return self._read(request, 2_097_152)
            except HTTPError as error:
                if error.code == 401 and attempt == 0:
                    self._authenticate(error.headers.get("Www-Authenticate", ""))
                    continue
                raise RegistryError("Upstream manifest unavailable; response withheld") from error
            except (OSError, ValueError, TypeError) as error:
                raise RegistryError("Upstream manifest read failed; response withheld") from error
        raise RegistryError("Upstream authentication did not authorize the manifest")

    def resolve(self, record: dict, platform: str) -> Resolution:
        return resolve_documents(record, platform, self.manifest(record["image"].rsplit("@", 1)[1]),
                                 self.manifest(record["platforms"][platform]))


def retained_subject(folder: Path, policy: Path, platform: str, config: Path = CONFIG) -> dict:
    """Validate one immutable vendor artifact before it is consumed by smoke."""
    record = dependency(config)
    names = ("upstream-index.json", "upstream-manifest.json", "upstream-subject.json",
             "scan.json", "sbom.spdx.json", "inventory.json")
    if folder.is_symlink() or any((folder / name).is_symlink() or not (folder / name).is_file() for name in names):
        raise ValueError("Complete regular upstream evidence files are required")
    resolution = resolve_documents(record, platform, (folder / names[0]).read_bytes(), (folder / names[1]).read_bytes())
    if load_json(folder / "upstream-subject.json") != resolution.subject:
        raise ValueError("Recorded upstream provenance differs from its manifest bytes")
    scan, sbom = load_json(folder / "scan.json"), load_json(folder / "sbom.spdx.json")
    assessed = inventory(scan, sbom, load_json(policy), image=resolution.subject["image"], platform=platform,
                         today=date.today(), upstream_component="redis")
    previous = load_json(folder / "inventory.json")
    hashes = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in
              (("scan", folder / "scan.json"), ("sbom", folder / "sbom.spdx.json"), ("policy", policy))}
    if (scan["Metadata"].get("ImageID") != resolution.subject["config_digest"] or assessed["blocking_findings"]
            or previous.get("subject") != assessed["subject"] or previous.get("blocking_findings") != 0
            or previous.get("inputs_sha256") != hashes):
        raise ValueError("Upstream evidence is mismatched, stale or still blocking")
    return {"subject": resolution.subject,
            "blocking_findings": assessed["blocking_findings"],
            "unreviewed_findings": assessed["unreviewed_findings"],
            "evidence_sha256": {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in names}}


def retained_dependency(evidence: Path, policy: Path, config: Path = CONFIG) -> dict:
    """Revalidate both vendor subjects from retained immutable bytes before writes."""
    record, subjects = dependency(config), {}
    for platform in PLATFORMS:
        validated = retained_subject(evidence / f"upstream-redis-{platform.replace('/', '-')}", policy, platform, config)
        subject = validated["subject"]
        subjects[platform] = {"image": subject["image"], "config_digest": subject["config_digest"],
                              "evidence_sha256": validated["evidence_sha256"]}
    return {**record, "index_digest": record["image"].rsplit("@", 1)[1], "subjects": subjects,
            "configuration_sha256": hashlib.sha256(config.read_bytes()).hexdigest(),
            "managed_by_threatlens": False,
            "provenance": "Vendor-owned immutable dependency; no ThreatLens alias, push or attestation."}
