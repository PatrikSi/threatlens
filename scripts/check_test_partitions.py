#!/usr/bin/env python3
"""Reject missing, overlapping or inconsistent backend test lane manifests."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def validate(manifests: list[dict]) -> dict:
    names = {x.get("partition") for x in manifests}
    if len(names) != len(manifests) or names not in (
        {"unit", "services"}, {"unit", "services-a", "services-b"},
    ):
        raise ValueError("Exactly one unit and a complete nonoverlapping services partition set are required")
    revisions = {x.get("revision") for x in manifests}
    if len(revisions) != 1:
        raise ValueError("Partition source revisions disagree")
    if os.environ.get("GITHUB_SHA") and revisions != {os.environ["GITHUB_SHA"]}:
        raise ValueError("Partition evidence belongs to a different workflow revision")
    expected = None
    selected: set[str] = set()
    counts = {}
    for row in manifests:
        all_ids, chosen = row.get("all_collected"), row.get("selected")
        if not isinstance(all_ids, list) or not all_ids or not isinstance(chosen, list) or not chosen:
            raise ValueError("Collection and selected test lists must be nonempty")
        if not all(isinstance(x, str) and x for x in [*all_ids, *chosen]):
            raise ValueError("Every test identifier must be a nonempty string")
        if len(set(all_ids)) != len(all_ids) or len(set(chosen)) != len(chosen):
            raise ValueError("Duplicate test identifiers in partition evidence")
        current = set(all_ids)
        if expected is not None and current != expected:
            raise ValueError("Full test collections differ between lanes")
        expected = current
        if not set(chosen) <= expected or selected.intersection(chosen):
            raise ValueError("Partition tests overlap or were not collected")
        selected.update(chosen)
        counts[row["partition"]] = len(chosen)
    if selected != expected:
        raise ValueError("Partition union does not cover the full collected suite")
    return {"revision": manifests[0].get("revision"), "collected": len(expected), "partitions": counts}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        result = validate([json.loads(p.read_text()) for p in args.manifests])
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(1, f"Backend partition evidence failed: {exc}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
