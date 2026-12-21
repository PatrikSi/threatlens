"""Shared vendor identity and configuration source for disposable Redis gates."""
from __future__ import annotations

from pathlib import Path
import json
import re

from security.external_redis import CONFIG, dependency


ROOT = Path(__file__).resolve().parents[1]


def default_image() -> str:
    return dependency()["image"]


def image_reference(value: str, platform: str) -> str:
    record = dependency()
    if platform not in record["platforms"] or value not in {
        record["image"], record["repository"] + "@" + record["platforms"][platform],
    }:
        raise ValueError("Redis runtime must use the canonical official platform or index reference")
    return value


def previous_reference(value: str) -> str:
    record = json.loads(CONFIG.read_text())["qualification_fixtures"]["redis_previous"]
    match = re.fullmatch(r"docker\.io/library/redis:([0-9]+\.[0-9]+\.[0-9]+)-alpine3\.22@sha256:[a-f0-9]{64}", value)
    if match is None or value != record["image"] or record["server_version"] != match.group(1):
        raise ValueError("Redis rollback must use the exact canonical Alpine fixture")
    return value


def command() -> list[str]:
    source = (ROOT / "scripts/redis/start-redis.sh").read_text(encoding="utf-8")
    if not source.startswith("#!/bin/sh\n") or "\0" in source:
        raise ValueError("Redis launcher source is invalid")
    return ["/bin/sh", "-ec", source]
