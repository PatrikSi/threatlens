#!/usr/bin/env python3
"""Scan Git history/changes while retaining only redacted finding coordinates."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def commit(repository: Path, ref: str) -> str:
    result = subprocess.run(["git", "-C", str(repository), "rev-parse", "--verify",
                             "--end-of-options", f"{ref}^{{commit}}"],
                            capture_output=True, text=True, timeout=15, check=True)
    value = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", value):
        raise ValueError("Git did not return a commit identifier")
    return value


def sanitized_report(raw: list) -> list[dict]:
    if not isinstance(raw, list):
        raise TypeError("Secret scanner did not return a finding list")
    # Match, Secret, commit Message and scanner descriptions may contain submitted
    # credentials. Deliberately retain coordinates only, even with --redact.
    allowed = ("RuleID", "File", "StartLine", "EndLine", "Commit", "Fingerprint")
    results = []
    for row in raw:
        if not isinstance(row, dict) or not row.get("RuleID") or not row.get("File"):
            raise ValueError("Malformed secret scanner finding")
        results.append({field: row[field] for field in allowed if field in row})
    return results


def scan(*, repository: Path, executable: str, output: Path, base: str | None, history: bool) -> int:
    if history and base:
        raise ValueError("Select changes or historical review, not both")
    revision = commit(repository, "HEAD")
    baseline = commit(repository, base) if base else None
    log_options = "--all" if history else (f"{baseline}..{revision}" if baseline else "-1")
    scanner_environment = {
        key: value for key, value in os.environ.items()
        if key not in {"GITLEAKS_CONFIG", "GITLEAKS_CONFIG_TOML"}
    }
    with tempfile.TemporaryDirectory(prefix="threatlens-secret-scan-") as temporary:
        report = Path(temporary) / "private-report.json"
        result = subprocess.run([
            executable, "git", str(repository), "--redact=100", "--no-banner",
            "--ignore-gitleaks-allow",
            "--report-format", "json", "--report-path", str(report),
            "--log-opts", log_options,
        ], check=False, capture_output=True, timeout=300, env=scanner_environment)
        if result.returncode not in {0, 1}:
            raise RuntimeError(f"Secret scanner failed with status {result.returncode}; raw output withheld")
        if not report.is_file():
            raise RuntimeError("Secret scanner did not write its report")
        findings = sanitized_report(json.loads(report.read_text()))
    if bool(findings) != (result.returncode == 1):
        raise ValueError("Secret scanner status disagrees with findings")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "schema_version": 1, "tool": "gitleaks", "revision": revision,
        "baseline": baseline, "scope": "history" if history else "changes",
        "findings": findings, "finding_count": len(findings),
        "qualification": "Finding coordinates only; possible secrets and commit messages are withheld.",
    }, indent=2) + "\n")
    print(f"Secret scan: {len(findings)} finding(s); sanitized coordinates saved")
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument("--gitleaks", default="gitleaks")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base")
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    try:
        return scan(repository=args.repository.resolve(), executable=args.gitleaks,
                    output=args.output, base=args.base, history=args.history)
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Secret scan unavailable: {type(error).__name__}; raw output withheld\n")


if __name__ == "__main__":
    raise SystemExit(main())
