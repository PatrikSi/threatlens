from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("check_test_partitions", REPO / "scripts/check_test_partitions.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_real_pytest_lanes_cover_unit_integration_capacity_and_future_tests(tmp_path):
    for directory in ("unit", "integration", "capacity", "future"):
        path = tmp_path / "tests" / directory / f"test_{directory}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"def test_{directory}():\n    assert True\n")
    manifests = []
    for partition in ("unit", "services-a", "services-b"):
        output = tmp_path / f"{partition}.json"
        env = {**os.environ, "PYTHONPATH": str(REPO / "backend")}
        result = subprocess.run([
            sys.executable, "-m", "pytest", "-p", "scripts.test_partition", "-q",
            "--override-ini=addopts=", f"--partition={partition}",
            f"--partition-manifest={output}", "tests",
        ], cwd=tmp_path, env=env, text=True, capture_output=True, timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        manifests.append(json.loads(output.read_text()))
    assert checker.validate(manifests)["partitions"] == {"unit": 1, "services-a": 2, "services-b": 1}
    assert checker.validate(manifests)["collected"] == 4


@pytest.mark.parametrize("corruption", ["missing_lane", "overlap", "dropped", "different_collection", "different_revision"])
def test_partition_evidence_rejects_lost_or_inconsistent_tests(corruption, monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "same")
    unit = {"partition": "unit", "revision": "same", "all_collected": ["a", "b"], "selected": ["a"]}
    services = {"partition": "services", "revision": "same", "all_collected": ["a", "b"], "selected": ["b"]}
    manifests = [unit, services]
    if corruption == "missing_lane":
        manifests.pop()
    elif corruption == "overlap":
        services["selected"] = ["a", "b"]
    elif corruption == "dropped":
        unit["all_collected"] = services["all_collected"] = ["a", "b", "c"]
    elif corruption == "different_collection":
        services["all_collected"] = ["b", "c"]
    else:
        services["revision"] = "different"
    messages = {
        "missing_lane": "Exactly one unit and a complete",
        "overlap": "overlap",
        "dropped": "does not cover",
        "different_collection": "collections differ",
        "different_revision": "revisions disagree",
    }
    with pytest.raises(ValueError, match=messages[corruption]):
        checker.validate(manifests)
