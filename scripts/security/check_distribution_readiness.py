#!/usr/bin/env python3
"""Fail closed before external infrastructure publication until an owner review exists.

This verifies a release-owner record, not legal clearance or acceptance of terms.
It deliberately does not gate local builds, tests or ordinary pull requests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from distribution.public_source import valid_artifact, verify_public_source

DELIVERY_MODEL = "public-oci-images-via-ghcr"


def _references(value: object) -> bool:
    if not isinstance(value, list) or not value:
        return False
    for reference in value:
        if not isinstance(reference, str) or not reference.strip():
            return False
        parsed = urlsplit(reference)
        if parsed.scheme:
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.query or parsed.fragment):
                return False
        elif (not reference.startswith(("docs/", "config/")) or Path(reference).is_absolute()
              or ".." in Path(reference).parts or not Path(reference).is_file()):
            return False
    return True


def assess(record: dict, *, source_hash: str, today: date) -> dict:
    result = {"schema_version": 1, "publication_allowed": False, "legal_clearance": False,
              "sources_lock_sha256": source_hash, "delivery_model": DELIVERY_MODEL,
              "scope": "Release-owner engineering prerequisite only; does not accept terms or determine legal rights."}
    if not isinstance(record, dict) or record.get("schema_version") != 1:
        return {**result, "reason": "Missing or invalid release-owner distribution record"}
    if record.get("sources_lock_sha256") != source_hash:
        return {**result, "reason": "Distribution review is stale for the exact source lock"}
    if record.get("disposition") != "resolved":
        return {**result, "reason": "External publication is pending actual owner/reviewer determination"}
    if record.get("delivery_model") != DELIVERY_MODEL:
        return {**result, "reason": "Resolved review must cover the actual public OCI/GHCR delivery model"}
    for field in ("owner", "reviewer", "license_basis"):
        value = record.get(field)
        if not isinstance(value, str) or value.strip().lower() in {"", "pending", "todo", "tbd", "unknown"}:
            return {**result, "reason": f"Resolved distribution record requires actual {field}"}
    if record["owner"].strip() == record["reviewer"].strip():
        return {**result, "reason": "Distribution owner and independent reviewer must be identified separately"}
    try:
        reviewed = date.fromisoformat(record.get("reviewed", ""))
    except (ValueError, TypeError):
        return {**result, "reason": "Resolved distribution record requires its actual review date"}
    if reviewed > today:
        return {**result, "reason": "Distribution review date cannot be in the future"}
    if not _references(record.get("evidence")) or not _references(record.get("source_delivery_references")):
        return {**result, "reason": "Resolved distribution record requires evidence and source-delivery references"}
    if not valid_artifact(record.get("source_artifact")):
        return {**result, "reason": "Resolved review requires the pinned public corresponding-source artifact"}
    return {**result, "publication_allowed": True, "reason": "The exact source lock has a complete release-owner disposition record"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, default=Path("config/releases/infrastructure-distribution.json"))
    parser.add_argument("--source-lock", type=Path, default=Path("docker/infrastructure/sources.lock.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        observed = hashlib.sha256(args.source_lock.read_bytes()).hexdigest()
        record = json.loads(args.record.read_text())
        result = assess(record, source_hash=observed, today=date.today())
        if result["publication_allowed"]:
            try:
                result["source_delivery"] = verify_public_source(
                    record["source_artifact"], source_lock=Path("config/releases/postgres-source-packages.json"),
                    coverage=Path("config/releases/postgres-source-coverage.json"))
            except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile):
                result.update(publication_allowed=False, reason="Public corresponding-source artifact is unavailable or does not match")
    except (OSError, ValueError, TypeError):
        result = {"schema_version": 1, "publication_allowed": False, "legal_clearance": False,
                  "reason": "Distribution review/source record unavailable or malformed"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["reason"])
    return int(not result["publication_allowed"])


if __name__ == "__main__":
    raise SystemExit(main())
