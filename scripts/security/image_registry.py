"""Bounded, authenticated reads of the three first-party GHCR image families."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from http.client import HTTPException, IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

COMPONENTS = ("backend", "web", "postgres")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}\Z")
TAG = re.compile(r"(?:main|latest|sha-[a-f0-9]{7,40}|v?[0-9]+\.[0-9]+(?:\.[0-9]+)?)\Z")
REPOSITORY = re.compile(r"ghcr\.io/patriksi/threatlens-(backend|web|postgres)\Z")
ACCEPT = ("application/vnd.oci.image.index.v1+json, "
          "application/vnd.docker.distribution.manifest.list.v2+json, "
          "application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.v2+json")


class RegistryError(RuntimeError):
    """Registry identity or transport failure; response bodies are never exposed."""


class TransientRegistryError(RegistryError):
    """A read failed before a definitive response was available."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def repository(component: str) -> str:
    if component not in COMPONENTS:
        raise ValueError("Unsupported first-party image component")
    return "ghcr.io/patriksi/threatlens-" + component


class Registry:
    def __init__(self, *, opener=None, username: str | None = None, password: str | None = None):
        self.opener = opener or build_opener(NoRedirect())
        self.username = username if username is not None else os.environ.get("REGISTRY_USERNAME", "")
        self.password = password if password is not None else os.environ.get("REGISTRY_PASSWORD", "")
        self.tokens: dict[str, str] = {}

    def _read(self, request: Request, limit: int) -> tuple[bytes, object]:
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read(limit + 1)
                if len(raw) > limit:
                    raise RegistryError("Registry response exceeds its byte budget")
                return raw, response.headers
        except (IncompleteRead, ConnectionError) as error:
            raise TransientRegistryError("Registry connection interrupted; response withheld") from error
        except HTTPException as error:
            raise RegistryError("Invalid registry HTTP response; response withheld") from error

    def _authenticate(self, name: str, challenge: str) -> None:
        fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        if (not challenge.startswith("Bearer ") or fields.get("realm") != "https://ghcr.io/token"
                or fields.get("service") != "ghcr.io"):
            raise RegistryError("Unexpected registry authentication authority")
        scope = "repository:" + name.removeprefix("ghcr.io/") + ":pull"
        if fields.get("scope") not in {None, scope}:
            raise RegistryError("Unexpected registry authentication scope")
        request = Request("https://ghcr.io/token?" + urlencode({"service": "ghcr.io", "scope": scope}))
        if self.username or self.password:
            encoded = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
            request.add_header("Authorization", "Basic " + encoded)
        try:
            raw, _ = self._read(request, 65_536)
            response = json.loads(raw)
            if not isinstance(response, dict):
                raise RegistryError("Malformed registry authentication response")
            token = response.get("token") or response.get("access_token")
            if not isinstance(token, str) or not token:
                raise RegistryError("Registry did not issue a scoped token")
            self.tokens[name] = token
        except (HTTPError, OSError, ValueError, TypeError) as error:
            raise RegistryError("Registry authentication failed; response withheld") from error

    def _get(self, name: str, path: str) -> tuple[bytes, object] | None:
        if not REPOSITORY.fullmatch(name):
            raise ValueError("Only first-party GHCR repositories may receive credentials")
        url = "https://ghcr.io/v2/" + name.removeprefix("ghcr.io/") + "/" + path
        for attempt in range(2):
            request = Request(url, headers={"Accept": ACCEPT})
            if name in self.tokens:
                request.add_header("Authorization", "Bearer " + self.tokens[name])
            try:
                return self._read(request, 2_097_152)
            except HTTPError as error:
                if error.code in {302, 307} and path.startswith("blobs/"):
                    location = error.headers.get("Location", "")
                    parsed = urlsplit(location)
                    if (parsed.scheme != "https" or parsed.hostname != "pkg-containers.githubusercontent.com"
                            or parsed.port is not None or parsed.username or parsed.password or parsed.fragment):
                        raise RegistryError("Unexpected registry blob redirect authority") from error
                    # GHCR stores blobs on its public GitHub CDN. Never forward
                    # registry credentials or persist the signed redirect URL.
                    try:
                        return self._read(Request(location), 2_097_152)
                    except (HTTPError, OSError) as redirect_error:
                        raise RegistryError("Registry blob download failed; response withheld") from redirect_error
                if error.code == 404:
                    if attempt == 0 and name not in self.tokens and (self.username or self.password):
                        self._authenticate(name, 'Bearer realm="https://ghcr.io/token",service="ghcr.io"')
                        continue
                    return None  # Verified HTTP status, never a parsed CLI/network error.
                if error.code == 401 and attempt == 0:
                    self._authenticate(name, error.headers.get("WWW-Authenticate", ""))
                    continue
                if error.code in {408, 429, 500, 502, 503, 504}:
                    raise TransientRegistryError(f"Registry returned HTTP {error.code}; response withheld") from error
                raise RegistryError(f"Registry returned HTTP {error.code}; response withheld") from error
            except OSError as error:
                reason = error.reason if isinstance(error, URLError) else error
                if isinstance(reason, (TimeoutError, ConnectionError)):
                    raise TransientRegistryError("Registry connection interrupted; response withheld") from error
                raise RegistryError("Registry transport failed; response withheld") from error
        raise RegistryError("Registry authentication did not converge")

    def manifest(self, name: str, reference: str) -> dict | None:
        if not (DIGEST.fullmatch(reference) or TAG.fullmatch(reference)):
            raise ValueError("Unsupported registry reference")
        result = self._get(name, "manifests/" + reference)
        if result is None:
            return None
        raw, headers = result
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        if headers.get("Docker-Content-Digest") != digest or (DIGEST.fullmatch(reference) and reference != digest):
            raise RegistryError("Registry manifest content/digest linkage failed")
        try:
            document = json.loads(raw)
        except ValueError as error:
            raise RegistryError("Malformed registry manifest") from error
        if not isinstance(document, dict) or document.get("schemaVersion") != 2:
            raise RegistryError("Unsupported registry manifest schema")
        return {"digest": digest, "document": document}

    def resolve(self, component: str, tag: str, platform: str) -> dict:
        if platform not in {"linux/amd64", "linux/arm64"} or not TAG.fullmatch(tag):
            raise ValueError("Unsupported requested image tag/platform")
        name = repository(component)
        index = self.manifest(name, tag)
        if index is None:
            raise RegistryError("Requested published image is absent")
        operating_system, architecture = platform.split("/")
        members = index["document"].get("manifests")
        if not isinstance(members, list):
            raise RegistryError("Image index does not contain a platform manifest list")
        matches = [row for row in members
                   if isinstance(row, dict) and isinstance(row.get("platform"), dict)
                   and row["platform"].get("os") == operating_system
                   and row.get("platform", {}).get("architecture") == architecture]
        if (len(matches) != 1 or not isinstance(matches[0].get("digest"), str)
                or not DIGEST.fullmatch(matches[0]["digest"])):
            raise RegistryError("Image index does not identify exactly one requested platform")
        digest = matches[0]["digest"]
        return {**self.platform_subject(component, digest, platform), "tag": tag,
                "index_digest": index["digest"], "index": index["document"]}

    def platform_subject(self, component: str, digest: str, platform: str) -> dict:
        if platform not in {"linux/amd64", "linux/arm64"} or not DIGEST.fullmatch(digest):
            raise ValueError("An exact supported platform subject is required")
        operating_system, architecture = platform.split("/")
        name = repository(component)
        manifest = self.manifest(name, digest)
        if manifest is None:
            raise RegistryError("Image index points to a missing platform manifest")
        descriptor = manifest["document"].get("config")
        if (not isinstance(descriptor, dict) or not isinstance(descriptor.get("digest"), str)
                or not DIGEST.fullmatch(descriptor["digest"])):
            raise RegistryError("Platform manifest does not identify its image configuration")
        config_digest = descriptor["digest"]
        result = self._get(name, "blobs/" + config_digest)
        if result is None or "sha256:" + hashlib.sha256(result[0]).hexdigest() != config_digest:
            raise RegistryError("Platform image configuration linkage failed")
        try:
            config = json.loads(result[0])
        except ValueError as error:
            raise RegistryError("Malformed platform image configuration") from error
        if not isinstance(config, dict) or (config.get("os"), config.get("architecture")) != (operating_system, architecture):
            raise RegistryError("Platform image configuration has another architecture")
        titles = {"backend": "ThreatLens Backend", "web": "ThreatLens Web",
                  "postgres": "ThreatLens PostgreSQL"}
        settings = config.get("config")
        labels = settings.get("Labels", {}) if isinstance(settings, dict) else {}
        if (not isinstance(labels, dict) or labels.get("org.opencontainers.image.title") != titles[component]
                or component == "postgres" and labels.get("io.threatlens.component") != component):
            raise RegistryError("Platform configuration does not identify the requested first-party component")
        return {"component": component, "platform": platform, "image": name + "@" + digest,
                "config_digest": config_digest,
                "app_version": labels.get("org.opencontainers.image.version"),
                "vcs_ref": labels.get("org.opencontainers.image.revision")}
