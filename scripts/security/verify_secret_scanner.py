#!/usr/bin/env python3
"""Prove the installed scanner/config still detects a synthetic, inactive canary."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from secret_scan import scan


def validate_config(config: Path) -> None:
    settings = tomllib.loads(config.read_text())
    if settings.get("extend") != {"useDefault": True} or "allowlist" in settings or "allowlists" in settings:
        raise ValueError("Default scanner rules must remain enabled without global exclusions")
    rules = settings.get("rules", [])
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        raise TypeError("Scanner rules must be a list of objects")
    if len(rules) != 1 or rules[0].get("id") != "generic-api-key" or set(rules[0]) != {"id", "allowlists"}:
        raise ValueError("Reviewed configuration only extends generic-key exceptions")
    for exception in rules[0]["allowlists"]:
        if (exception.get("condition") != "AND" or not exception.get("paths")
                or not exception.get("regexes") or exception.get("regexTarget") not in {"line", "match", "secret"}
                or set(exception) != {"description", "condition", "paths", "regexes", "regexTarget"}):
            raise ValueError("Scanner exceptions require both explicit paths and bounded content")
        if any(not value.startswith("^") or not value.endswith("$")
               for value in [*exception["paths"], *exception["regexes"]]):
            raise ValueError("Scanner exception expressions must be anchored")


def verify(executable: str, config: Path, output: Path) -> None:
    validate_config(config)
    with tempfile.TemporaryDirectory(prefix="threatlens-secret-canary-") as temporary:
        root = Path(temporary)
        shutil.copyfile(config, root / ".gitleaks.toml")
        evidence = root / "docs/reference/api.md"
        evidence.parent.mkdir(parents=True)
        # A fixed inactive value makes this a deterministic policy check. Avoid
        # English fixture prefixes that the scanner's built-in stopwords ignore.
        canary = hashlib.sha256(b"ThreatLens inactive scanner fixture version one").hexdigest()
        evidence.write_text(
            "- OpenAPI contract anchor: `openapi-sha256:" + "a" * 64 + "`\n"
            + 'api_key = "' + canary + '"\n'
        )
        for arguments in (["init", "-q"], ["add", "."],
                          ["-c", "user.name=Patrik", "-c", "user.email=patrik@local",
                           "commit", "-qm", "Create inactive security scanner fixture"]):
            subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, check=True, timeout=15)
        report = root / "sanitized.json"
        status = scan(repository=root, executable=executable, output=report, base=None, history=True)
        result = json.loads(report.read_text())
        if status != 1 or len(result["findings"]) != 1:
            raise RuntimeError("Scanner/config did not distinguish public metadata from an inactive canary")
        finding = result["findings"][0]
        if finding.get("File") != "docs/reference/api.md" or finding.get("StartLine") != 2:
            raise RuntimeError("Scanner/config reported the wrong fixture coordinate")
        if canary in report.read_text():
            raise RuntimeError("Sanitized scanner output retained the inactive canary")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "schema_version": 1, "passed": True,
        "checks": ["public-contract-hash-accepted", "inactive-canary-detected", "finding-output-sanitized"],
    }, indent=2) + "\n")
    print("Secret scanner canary/config/privacy checks passed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gitleaks", required=True)
    parser.add_argument("--config", type=Path, default=Path(".gitleaks.toml"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        verify(args.gitleaks, args.config, args.output)
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Secret scanner verification failed: {type(error).__name__}; raw output withheld\n")


if __name__ == "__main__":
    main()
