from __future__ import annotations

import importlib.metadata
from pathlib import Path

import pytest

from scripts.check_dependency_environment import collect_pins, inspect_environment


def test_nested_local_requirements_and_extras(tmp_path: Path):
    (tmp_path / "runtime.txt").write_text("Authlib==1.9.6\npsycopg[binary]==3.3.9\n")
    (tmp_path / "dev.txt").write_text("-r runtime.txt\npytest==9.0.3 # runner\n")
    assert collect_pins(tmp_path / "dev.txt", root=tmp_path) == {
        "authlib": "1.9.6", "psycopg": "3.3.9", "pytest": "9.0.3",
    }


@pytest.mark.parametrize("line", ["Authlib>=1.9", "Authlib==1.*", "-r ../outside.txt"])
def test_ambiguous_or_external_inputs_fail_closed(tmp_path: Path, line: str):
    path = tmp_path / "requirements.txt"
    path.write_text(line)
    with pytest.raises(ValueError):
        collect_pins(path, root=tmp_path)


def test_conflicting_nested_pins_rejected(tmp_path: Path):
    (tmp_path / "runtime.txt").write_text("Authlib==1.9.6\n")
    path = tmp_path / "dev.txt"
    path.write_text("-r runtime.txt\nAuthlib==1.9.7\n")
    with pytest.raises(ValueError, match="Conflicting"):
        collect_pins(path, root=tmp_path)


def test_drift_reports_missing_and_wrong_versions():
    def installed(name):
        if name == "missing":
            raise importlib.metadata.PackageNotFoundError(name)
        return {"current": "2.0", "old": "1.0"}[name]

    assert inspect_environment({"current": "2.0", "old": "2.0", "missing": "1.0"}, lookup=installed) == [
        {"package": "missing", "expected": "1.0", "installed": None},
        {"package": "old", "expected": "2.0", "installed": "1.0"},
    ]
