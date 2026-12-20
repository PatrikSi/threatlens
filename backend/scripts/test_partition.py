"""Deterministic pytest lanes with complete collection evidence.

Load explicitly with ``-p scripts.test_partition``. Ordinary local pytest keeps
its full-suite behavior; capacity opt-ins and skip conditions remain unchanged.
"""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path

import pytest


def pytest_addoption(parser):
    group = parser.getgroup("threatlens-partition")
    group.addoption("--partition", choices=("unit", "services", "services-a", "services-b"))
    group.addoption("--partition-manifest", type=Path)


def partition_for(nodeid: str) -> str:
    normalized = nodeid.replace("\\", "/")
    if normalized.startswith("tests/unit/"):
        return "unit"
    # Keep every case in a module together, preserving its fixture/order context.
    module = normalized.split("::", 1)[0]
    return "services-a" if hashlib.sha256(module.encode()).digest()[0] % 2 == 0 else "services-b"


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    partition = config.getoption("--partition")
    output = config.getoption("--partition-manifest")
    if not partition:
        return
    all_ids = [item.nodeid for item in items]
    def belongs(item):
        assigned = partition_for(item.nodeid)
        return assigned == partition or partition == "services" and assigned.startswith("services-")

    selected = [item for item in items if belongs(item)]
    deselected = [item for item in items if not belongs(item)]
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({
            "schema_version": 1,
            "partition": partition,
            "revision": os.environ.get("GITHUB_SHA"),
            "all_collected": all_ids,
            "selected": [item.nodeid for item in selected],
        }, indent=2) + "\n", encoding="utf-8")
