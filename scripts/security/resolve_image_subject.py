#!/usr/bin/env python3
"""Resolve one first-party image tag to a verified exact platform subject."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

try:
    from .image_registry import COMPONENTS, Registry, RegistryError
except ImportError:
    from image_registry import COMPONENTS, Registry, RegistryError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--component", choices=COMPONENTS, required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--platform", choices=("linux/amd64", "linux/arm64"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = Registry().resolve(args.component, args.tag, args.platform)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n")
        if destination := os.environ.get("GITHUB_OUTPUT"):
            with open(destination, "a") as output:
                output.write("image=" + result["image"] + "\n")
    except (OSError, ValueError, TypeError, RegistryError) as error:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"passed": False, "component": args.component,
            "platform": args.platform, "error": type(error).__name__,
            "error_detail": "Subject resolution failed; registry responses withheld"}, indent=2) + "\n")
        parser.exit(1, f"Image subject resolution failed: {type(error).__name__}; response withheld\n")


if __name__ == "__main__":
    main()
