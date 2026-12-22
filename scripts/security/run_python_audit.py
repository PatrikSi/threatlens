"""Run strict pip-audit and apply the documented ThreatLens 2.4.0 risk decision."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALLED = ["-m", "pip_audit", "--strict"]
LOCKED = [
    *INSTALLED,
    "--no-deps",
    "--disable-pip",
    "-r",
    "backend/requirements-lock.txt",
]
ADVISORY = "CVE-2026-137940"
EXPIRES = date(2027, 1, 22)  # Exclusive, UTC. See docs/releases/2.4.0.md.


def assess(report: dict, status: int, version: str, today: date) -> bool:
    """Return whether the sole exception was used. Reject incomplete scans."""
    dependencies = report["dependencies"]
    if not isinstance(dependencies, list) or not dependencies or report["fixes"] != []:
        raise ValueError("Incomplete audit")
    findings = []
    for package in dependencies:
        if not isinstance(package, dict) or set(package) != {
            "name",
            "version",
            "vulns",
        }:
            raise ValueError("Skipped or malformed dependency")
        name, pin, vulns = package["name"], package["version"], package["vulns"]
        if not all(isinstance(s, str) and s for s in (name, pin)) or not isinstance(
            vulns, list
        ):
            raise ValueError("Invalid dependency")
        for finding in vulns:
            findings.append((name, pin, finding["id"], finding["fix_versions"]))
            print(
                f"pip-audit finding: {name} {pin} {finding['id']} fixes={finding['fix_versions']!r}"
            )
    if status == 0 and not findings:
        return False
    if (
        status == 1
        and version == "2.4.0"
        and date(2026, 12, 22) <= today < EXPIRES
        and findings == [("pillow", "13.0.0", ADVISORY, [])]
    ):
        return True
    raise ValueError("Audit failed")


def main(args: list[str]) -> int:
    if args not in (INSTALLED, LOCKED):
        sys.exit("Expected a strict installed or runtime lock audit")
    # Capture only this invocation. Strict collection errors can also exit 1.
    result = subprocess.run(
        [sys.executable, *args, "--format", "json"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        check=False,
    )
    try:
        accepted = assess(
            json.loads(result.stdout),
            result.returncode,
            (ROOT / "VERSION").read_text().strip(),
            datetime.now(UTC).date(),
        )
    except (ValueError, KeyError, TypeError):
        sys.exit(
            "Python dependency audit blocked by findings or incomplete scanner output"
        )
    if accepted:
        print(
            f"::warning::ThreatLens 2.4.0 accepts unfixed {ADVISORY} in Pillow 13.0.0 "
            f"until {EXPIRES} UTC (exclusive). See docs/releases/2.4.0.md."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
