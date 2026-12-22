"""Surface weekly scan totals without interpolating vendor text into Actions markup."""
from __future__ import annotations

import json
from pathlib import Path
import sys


def summary(inventory: dict) -> str:
    findings = inventory["findings"]
    if not isinstance(findings, list):
        raise ValueError("Invalid inventory")
    lines = ["### Platform advisory inventory", "", "| Severity | Fix available | No fix listed | Blocking |",
             "| --- | ---: | ---: | ---: |"]
    remaining = len(findings)
    for severity in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"):
        rows = [row for row in findings if row["severity"] == severity]
        remaining -= len(rows)
        fixes = sum(bool(row["fixed_version"]) for row in rows)
        blocking = sum(bool(row["blocking"]) for row in rows)
        lines.append(f"| {severity} | {fixes} | {len(rows) - fixes} | {blocking} |")
    if remaining:
        raise ValueError("Unexpected severity")
    lines.extend(["", "Counts include all package matches. Review the retained inventory for IDs,",
                  "installed versions, dispositions and the exact platform image."])
    return "\n".join(lines)


if __name__ == "__main__":
    print(summary(json.loads(Path(sys.argv[1]).read_text())))
