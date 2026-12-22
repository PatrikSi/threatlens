"""Check the complete private operational_metrics output without logging its contents."""

from __future__ import annotations

import re
import sys
import time

# Pin the operator-side contract independently of the container. A producer
# change requires an explicit collector update before it can replace evidence.
_CREDENTIALS = (
    "api_token",
    "service_account",
    "receiver",
    "publication",
    "webhook_auth",
    "webhook_signing",
    "research",
    "integration",
    "oidc",
    "ai",
)
_STATES = ("expired", "expiring", "unknown_age", "rotation_due", "current")
_WORK = ("ai", "poll", "processing", "attention")
_QUEUES = (
    "default",
    "ingest",
    "processing",
    "exports-v1",
    "notifications",
    "ai",
    "ai-reports-v2",
    "ai-reports-v3",
    "maintenance",
    "lifecycle-v1",
)
_FAMILIES = {
    "credentials": tuple(
        f',kind="{kind}",state="{state}"' for kind in _CREDENTIALS for state in _STATES
    ),
    "work_pending": tuple(f',kind="{kind}"' for kind in _WORK),
    "work_oldest_seconds": tuple(f',kind="{kind}"' for kind in _WORK),
    "redis_queue_depth": tuple(f',queue="{queue}"' for queue in _QUEUES),
    "runtime_observed_seconds": ("",),
}


def validate_metrics(raw: str, deployment: str) -> dict[str, int]:
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", deployment):
        raise ValueError("Invalid deployment")
    lines = raw.split("\n")
    if lines.pop() or not lines:
        raise ValueError("Unterminated observation")
    expected = {
        f'threatlens_{name}{{deployment="{deployment}"{suffix}}}'
        for name, labels in _FAMILIES.items()
        for suffix in labels
    }
    headers = {f"# TYPE threatlens_{name} gauge" for name in _FAMILIES}
    for line in lines:
        if line in headers:
            headers.remove(line)
            continue
        key, _, value = line.partition(" ")
        if key not in expected or not re.fullmatch("[0-9]{1,20}", value):
            raise ValueError("Unknown, duplicate or invalid sample")
        expected.remove(key)
    if (
        headers
        or expected
        or not lines[-1].startswith("threatlens_runtime_observed_seconds{")
    ):
        raise ValueError("Incomplete observation")
    timestamp = int(lines[-1].split()[-1])
    if timestamp < 1_000_000_000 or timestamp > time.time() + 60:
        raise ValueError("Invalid observation time")
    return {name: len(labels) for name, labels in _FAMILIES.items()}


if __name__ == "__main__":
    try:
        # Keep the trailing newline check byte-exact. Never echo unexpected input.
        data = sys.stdin.buffer.read(16385)
        if len(data) > 16384:
            raise ValueError("Oversized observation")
        validate_metrics(data.decode("ascii"), sys.argv[1])
    except (ValueError, IndexError, OSError):
        sys.exit("Invalid or incomplete ThreatLens runtime metrics")
