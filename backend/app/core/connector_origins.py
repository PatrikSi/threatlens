"""Deployment authority for the application's outbound delivery connectors."""
from __future__ import annotations

import json
import re
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Literal
from urllib.parse import urlsplit

HTTPConnector = Literal["ai", "webhook", "research_mcp"]
Origin = tuple[str, str, str, int]
ConnectorOrigins = frozenset[Origin] | None

_SCHEMES = {
    "ai": {"https", "http"},
    "webhook": {"https", "http"},
    "research_mcp": {"https"},
    "smtp": {"starttls", "smtps"},
}
_SMTP_MODES = {"starttls": "starttls", "ssl_tls": "smtps"}
_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")


def connector_address_allowed(value: str) -> bool:
    """Private opt-ins do not permit link-local or non-unicast socket targets."""
    ip = ip_address(value)
    if isinstance(ip, IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if isinstance(ip, IPv4Address) and ip.packed[0] == 0:
        return False
    return ip.is_loopback or not (
        ip.is_multicast or ip.is_unspecified or ip.is_link_local or ip.is_reserved
    )


def _host(value: str) -> str:
    if not value.isascii() or "%" in value:
        raise ValueError("Use exact ASCII hostnames or IP literals")
    try:
        address = ip_address(value)
    except ValueError:
        host = value.lower()
        if (
            len(host) > 253 or not all(_LABEL.fullmatch(label) for label in host.split("."))
            or all(label.isdigit() for label in host.split("."))
        ):
            raise ValueError("Invalid connector hostname") from None
        return host
    if not connector_address_allowed(value):
        raise ValueError("Unsupported connector address")
    return str(address)


def _origin(kind: str, url: str, *, configured: bool = False) -> Origin:
    if "\\" in url or any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError("Invalid connector URL")
    parts = urlsplit(url)
    if (
        parts.scheme not in _SCHEMES[kind] or not parts.hostname or parts.username is not None
        or parts.password is not None or parts.netloc.endswith(":") or parts.port == 0
        or (configured and (parts.path or "?" in url or "#" in url or url.strip() != url))
    ):
        raise ValueError("Expected an exact connector origin")
    port = parts.port
    if port is None:
        if kind == "smtp":
            raise ValueError("SMTP requires an explicit port")
        port = 443 if parts.scheme == "https" else 80
    host = _host(parts.hostname)
    # Reject ambiguous bracketed IPv6 suffixes, zero-padded ports, and names
    # interpreted differently by the URL parser and the HTTP transport.
    authority = f"[{parts.hostname}]" if ":" in host else host
    if parts.port is not None:
        authority += f":{port}"
    if parts.netloc.lower() != authority:
        raise ValueError("Ambiguous connector authority")
    return kind, parts.scheme, host, port


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate connector keys")
    return result


def parse_connector_origins(raw: object) -> ConnectorOrigins:
    # Blank preserves existing destination policy. An empty object denies
    # everything, and any omitted connector family is denied when enabled.
    if raw is None or raw == "":
        return None
    try:
        if not isinstance(raw, str) or len(raw) > 65_536:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=_unique_pairs)
        if not isinstance(data, dict):
            raise ValueError
        result: set[Origin] = set()
        for kind, entries in data.items():
            if kind not in _SCHEMES or not isinstance(entries, list) or len(entries) > 128:
                raise ValueError
            for entry in entries:
                if not isinstance(entry, str) or len(entry) > 512:
                    raise ValueError
                result.add(_origin(kind, entry, configured=True))
        return frozenset(result)
    except (ValueError, RecursionError):
        raise ValueError("OUTBOUND_CONNECTOR_ORIGINS_JSON requires an object of exact connector origins") from None


def http_connector_allowed(policy: ConnectorOrigins, kind: HTTPConnector, url: str) -> bool:
    if policy is None:
        return True
    try:
        return _origin(kind, url) in policy
    except ValueError:
        return False


def smtp_connector_allowed(policy: ConnectorOrigins, *, host: str, port: int, security: str) -> bool:
    if policy is None:
        return True
    try:
        return ("smtp", _SMTP_MODES[security], _host(host), port) in policy
    except (KeyError, ValueError):
        return False
