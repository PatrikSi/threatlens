#!/usr/bin/env python3
"""Keep the paste-only Redis command aligned with its reviewed shell source."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
BEGIN = "        # BEGIN generated Redis launcher; do not edit\n"
END = "        # END generated Redis launcher\n"


def synchronized_compose(compose: str, source: bytes) -> str:
    if compose.count(BEGIN) != 1 or compose.count(END) != 1:
        raise ValueError("Compose must contain exactly one Redis launcher marker pair")
    start, end = compose.index(BEGIN) + len(BEGIN), compose.index(END)
    if end < start:
        raise ValueError("Compose Redis launcher markers are out of order")
    # Compose consumes one dollar from $$; the container shell receives the
    # original script, without interpolating deployment secrets while rendering.
    block = "".join("        " + line + "\n" for line in source.decode("utf-8").replace("$", "$$").splitlines())
    return compose[:start] + block + compose[end:]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = ROOT / "docker-compose.yml"
    original = path.read_text(encoding="utf-8")
    try:
        updated = synchronized_compose(original, (ROOT / "scripts/redis/start-redis.sh").read_bytes())
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    if original == updated:
        return 0
    if args.check:
        print("Compose Redis launcher is stale. Run: python3 scripts/redis/sync-compose-command.py", file=sys.stderr)
        return 1
    path.write_text(updated, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
