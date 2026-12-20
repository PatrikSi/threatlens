#!/usr/bin/env python3
"""Report drift from tracked pins without installing or modifying packages."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND = Path(__file__).resolve().parents[1]
PROFILES = {
    "runtime": "requirements-lock.txt",
    "development": "requirements-dev.txt",
    "sdk": "requirements-mcp-test.txt",
}


def collect_pins(path: Path, *, root: Path, seen: set[Path] | None = None) -> dict[str, str]:
    """Follow only local tracked-style includes; reject ambiguous inputs."""
    path, root = path.resolve(), root.resolve()
    if not path.is_relative_to(root):
        raise ValueError("Requirement includes must remain inside the backend directory")
    seen = set() if seen is None else seen
    if path in seen:
        return {}
    seen.add(path)
    pins: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-r ") or line.startswith("--requirement "):
            entries = collect_pins(path.parent / line.split(maxsplit=1)[1], root=root, seen=seen)
        else:
            requirement = Requirement(line)
            if requirement.marker and not requirement.marker.evaluate():
                continue
            specifiers = list(requirement.specifier)
            if requirement.url or len(specifiers) != 1 or specifiers[0].operator != "==" or "*" in specifiers[0].version:
                raise ValueError(f"Expected an exact tracked package pin: {requirement.name}")
            entries = {canonicalize_name(requirement.name): specifiers[0].version}
        for name, version in entries.items():
            if name in pins and pins[name] != version:
                raise ValueError(f"Conflicting tracked pins for {name}")
            pins[name] = version
    return pins


def inspect_environment(pins: dict[str, str], *, lookup=importlib.metadata.version) -> list[dict]:
    drift = []
    for name, expected in sorted(pins.items()):
        try:
            installed = lookup(name)
        except importlib.metadata.PackageNotFoundError:
            installed = None
        if installed != expected:
            drift.append({"package": name, "expected": expected, "installed": installed})
    return drift


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, default="development")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        pins = collect_pins(BACKEND / PROFILES[args.profile], root=BACKEND)
        drift = inspect_environment(pins)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Cannot inspect dependency environment: {exc}\n")
    result = {
        "profile": args.profile,
        "requirements": PROFILES[args.profile],
        "interpreter": sys.executable,
        "python": sys.version.split()[0],
        "checked": len(pins),
        "drift": drift,
        "matches_pins": not drift,
        "scope": "Exact required package versions only; extra packages and vulnerabilities require a separate audit.",
    }
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return int(bool(drift))


if __name__ == "__main__":
    raise SystemExit(main())
