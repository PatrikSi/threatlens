"""Verify public, component-specific application source assets before image pushes."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

try:
    from .public_source import MAX_BYTES, PublicAssetRedirects, verify_public_source
except ImportError:
    from public_source import MAX_BYTES, PublicAssetRedirects, verify_public_source

ARTIFACTS = {
    "backend": ("sources-backend-apt-", "backend-apt-sources.zip", "config/releases/backend-apt-source-packages.json"),
    "web": ("sources-web-alpine-", "web-alpine-sources.zip", "config/releases/application-web-source-lock.json"),
}


def valid_artifact(record: object, component: str) -> bool:
    if not isinstance(record, dict) or component not in ARTIFACTS or not isinstance(record.get("url"), str):
        return False
    try:
        prefix, filename, _ = ARTIFACTS[component]
        manifest = record["source_manifest_sha256"]
        parsed = urlsplit(record["url"])
        path = "/PatrikSi/threatlens/releases/download/" + prefix + manifest[:12] + "/" + filename
        return bool(parsed.scheme == "https" and parsed.netloc == "github.com" and parsed.path == path
                    and not parsed.query and not parsed.fragment
                    and all(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)
                            for value in (manifest, record["sha256"]))
                    and type(record["bytes"]) is int and 0 < record["bytes"] <= MAX_BYTES)
    except (KeyError, TypeError, ValueError):
        return False


def verify_component(artifact: dict, component: str, *, root: Path = Path(".")) -> dict:
    if not valid_artifact(artifact, component):
        raise ValueError("An exact component-specific public source artifact is required")
    lock = root / ARTIFACTS[component][2]
    if hashlib.sha256(lock.read_bytes()).hexdigest() != artifact["source_manifest_sha256"]:
        raise ValueError("Application source record is stale for the current lock")
    request = urllib.request.Request(artifact["url"], headers={"User-Agent": "ThreatLens-application-source-check/1"})
    opener = urllib.request.build_opener(PublicAssetRedirects())
    with tempfile.TemporaryDirectory(prefix="threatlens-application-source-") as temporary:
        archive = Path(temporary) / "sources.zip"
        with opener.open(request, timeout=60) as response, archive.open("xb") as stream:
            count, sha = 0, hashlib.sha256()
            while chunk := response.read(1024 * 1024):
                count += len(chunk)
                if count > artifact["bytes"]:
                    raise ValueError("Application source download exceeds its pinned size")
                stream.write(chunk)
                sha.update(chunk)
        if count != artifact["bytes"] or sha.hexdigest() != artifact["sha256"]:
            raise ValueError("Application source archive bytes differ")
        if component == "backend":
            from .backend_sources import verify_archive
            result = verify_archive(archive, artifact=artifact, lock=lock,
                                    coverage=root / "config/releases/backend-apt-source-coverage.json")
        else:
            from .application_sources import verify_archive
            result = verify_archive(archive, artifact=artifact, lock=lock)
        if not isinstance(result, dict) or result.get("passed") is not True or result.get("coverage_complete") is not True:
            raise ValueError("Application source coverage is incomplete")
    return {"passed": True, "coverage_complete": True, "component": component,
            "source_manifest_sha256": artifact["source_manifest_sha256"], "sha256": artifact["sha256"],
            "bytes": artifact["bytes"], "public_availability_verified": True,
            "scope": "Anonymous component source asset and declared coverage; shared PG public access requires the combined gate. No legal-clearance claim."}


def bind_shared_source(artifact: dict, *, root: Path = Path(".")) -> None:
    backend = json.loads((root / ARTIFACTS["backend"][2]).read_text())
    canonical = root / "config/releases/postgres-source-packages.json"
    expected = hashlib.sha256(canonical.read_bytes()).hexdigest()
    if (not isinstance(artifact, dict) or artifact.get("source_manifest_sha256") != expected
            or backend.get("shared_pg_source_manifest_sha256") != expected):
        raise ValueError("Backend shared source manifest differs from the canonical PG source lock")
    shared = backend.get("shared_pg_artifact")
    fields = ("url", "sha256", "bytes", "source_manifest_sha256")
    if not isinstance(shared, dict) or any(shared.get(key) != artifact.get(key) for key in fields):
        raise ValueError("Backend shared source artifact differs from the required PG public download")


def verify_all(artifacts: dict, *, postgres_artifact: dict | None = None, root: Path = Path(".")) -> dict:
    if not isinstance(artifacts, dict) or set(artifacts) != set(ARTIFACTS):
        raise ValueError("Both application source delivery records are required")
    if not all(valid_artifact(artifacts[name], name) for name in ARTIFACTS):
        raise ValueError("Application source artifact identity is invalid")
    if not isinstance(postgres_artifact, dict):
        raise ValueError("The actual shared PG source download is required")
    bind_shared_source(postgres_artifact, root=root)
    postgres = verify_public_source(postgres_artifact,
                                    source_lock=root / "config/releases/postgres-source-packages.json",
                                    coverage=root / "config/releases/postgres-source-coverage.json")
    applications = {name: verify_component(artifacts[name], name, root=root) for name in ARTIFACTS}
    applications["backend"]["shared_dependency_public_availability_verified"] = True
    return {"postgres": postgres, "applications": applications}
