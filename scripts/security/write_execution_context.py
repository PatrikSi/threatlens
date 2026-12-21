#!/usr/bin/env python3
"""Require matching native smoke architecture without claiming hardware qualification."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path


def context(requested: str, machine: str) -> dict:
    normalized = {"x86_64": "amd64", "amd64": "amd64",
                  "aarch64": "arm64", "arm64": "arm64"}.get(machine.lower())
    if normalized is None or requested != "linux/" + normalized:
        raise ValueError("Release smoke requires the requested platform to match the observed native runner")
    return {"requested_platform": requested, "runner_machine": machine,
            "execution_mode": "native-" + normalized,
            "native_arm_hardware_qualified": False,
            "scope": "Caller execution configuration; actual server transition results must also pass."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = context(args.platform, platform.machine())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
