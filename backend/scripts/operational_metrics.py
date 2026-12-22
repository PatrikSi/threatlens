"""Private operator CLI for bounded-cardinality application and rotation diagnostics."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core.config import get_settings
from app.core.redis_client import redis_client_from_url
from app.core.worker_queues import WORKER_QUEUES

# No credential, label, name, URL or unbounded identifier is exported to metrics.
_ISSUED = {
    "api_token": ("api_tokens", "created_at"),
    "service_account": ("service_account_credentials", "created_at"),
    "receiver": ("automation_receiver_credentials", "created_at"),
    "publication": ("publication_consumers", "credential_changed_at"),
}
_EXTERNAL = {
    "webhook_auth": ("webhook_credential_profiles", "auth_secret_encrypted IS NOT NULL"),
    "webhook_signing": ("webhook_credential_profiles", "signing_secret_encrypted IS NOT NULL"),
    "research": ("research_connectors", "credential_encrypted::jsonb IS DISTINCT FROM 'null'::jsonb AND credential_encrypted IS NOT NULL"),
    "integration": ("integration_instances", "secret_json IS NOT NULL AND secret_json::jsonb NOT IN ('null'::jsonb, '{}'::jsonb)"),
    "oidc": ("oidc_providers", "client_secret_encrypted IS NOT NULL"),
    "ai": ("ai_provider_configurations", "api_key_encrypted IS NOT NULL"),
}
_STATES = ("expired", "expiring", "unknown_age", "rotation_due", "current")
_WORK = {
    "ai": ("ai_task_runs", "created_at", "status = 'queued' AND finished_at IS NULL"),
    "poll": ("feeds", "coalesce(next_fetch_at, created_at)",
             "enabled AND (next_fetch_at IS NULL OR next_fetch_at <= now()) "
             "AND (dispatch_backoff_until IS NULL OR dispatch_backoff_until <= now())"),
    "processing": ("processing_work", "required_since_at", "status IN ('queued','retry_wait','waiting')"),
    "attention": ("processing_work", "required_since_at", "status = 'attention'"),
}


_CHANGED = {"webhook_auth": "auth_changed_at", "webhook_signing": "signing_changed_at"}


def inventory_query() -> str:
    pieces = [
        f"SELECT '{kind}' AS kind, id, expires_at, {issued} AS changed FROM {table} WHERE revoked_at IS NULL"
        for kind, (table, issued) in _ISSUED.items()
    ]
    pieces.extend(
        f"SELECT '{kind}', id, NULL::timestamptz, {_CHANGED.get(kind, 'credential_changed_at')} FROM {table} WHERE ({condition})"
        for kind, (table, condition) in _EXTERNAL.items()
    )
    return f"""
        SELECT *, CASE
            WHEN expires_at <= now() THEN 'expired'
            WHEN expires_at <= now() + make_interval(days => :warning) THEN 'expiring'
            WHEN changed IS NULL THEN 'unknown_age'
            WHEN changed <= now() - make_interval(days => :rotation) THEN 'rotation_due'
            ELSE 'current' END AS state
        FROM ({' UNION ALL '.join(pieces)}) AS credentials
    """


def attention(db: Connection, warning: int, rotation: int, offset: int) -> str:
    rows = db.execute(text(f"""
        SELECT kind, id, state, expires_at, changed FROM ({inventory_query()}) AS records
        WHERE state <> 'current' ORDER BY expires_at NULLS LAST, kind, id LIMIT 101 OFFSET :offset
    """), dict(warning=warning, rotation=rotation, offset=offset)).mappings().all()
    return json.dumps({"credentials": [dict(row) for row in rows[:100]],
                       "next_offset": offset + 100 if len(rows) > 100 else None}, default=str)


def metrics(db: Connection, broker: Any, deployment: str, warning: int, rotation: int) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", deployment):
        raise ValueError("Invalid deployment label")
    labels = f'deployment="{deployment}"'
    counts = {(kind, state): count for kind, state, count in db.execute(text(f"""
        SELECT kind, state, count(*) FROM ({inventory_query()}) AS records GROUP BY kind, state
    """), dict(warning=warning, rotation=rotation))}
    lines = ["# TYPE threatlens_credentials gauge"]
    for kind in (*_ISSUED, *_EXTERNAL):
        for state in _STATES:
            lines.append(f'threatlens_credentials{{{labels},kind="{kind}",state="{state}"}} {counts.get((kind, state), 0)}')
    work = []
    for kind, (table, age, condition) in _WORK.items():
        count, oldest = db.execute(text(f"""
            SELECT count(*), greatest(0, extract(epoch FROM now() - min({age})))::bigint
            FROM {table} WHERE {condition}
        """)).one()
        work.append((kind, count, oldest))
    for name, pos in (("pending", 1), ("oldest_seconds", 2)):
        lines.append(f"# TYPE threatlens_work_{name} gauge")
        for task in work:
            lines.append(f'threatlens_work_{name}{{{labels},kind="{task[0]}"}} {task[pos]}')
    with broker.pipeline(transaction=False) as pipe:
        for queue in WORKER_QUEUES:
            for suffix in ("", "\x06\x163", "\x06\x166", "\x06\x169"):
                pipe.llen(queue + suffix)
        sizes = pipe.execute()
    if len(sizes) != len(WORKER_QUEUES) * 4 or any(type(n) is not int or n < 0 for n in sizes):
        raise ValueError("Incomplete Redis queue observation")
    lines.append("# TYPE threatlens_redis_queue_depth gauge")
    for index, queue in enumerate(WORKER_QUEUES):
        depth = sum(sizes[index * 4:index * 4 + 4])
        lines.append(f'threatlens_redis_queue_depth{{{labels},queue="{queue}"}} {depth}')
    lines.extend(["# TYPE threatlens_runtime_observed_seconds gauge",
                  f'threatlens_runtime_observed_seconds{{{labels}}} {int(time.time())}'])
    return "\n".join(lines) + "\n"


def main() -> int:
    from app.db.session import engine

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment", required=True)
    parser.add_argument("--warning-days", type=int, default=14)
    parser.add_argument("--rotation-days", type=int, default=90)
    parser.add_argument("--attention", action="store_true", help="Private JSON list with record IDs")
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    if not 1 <= args.warning_days <= 365 or not 1 <= args.rotation_days <= 3650 or args.offset < 0:
        parser.error("Invalid warning, rotation or paging bounds")
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            db.execute(text("SET LOCAL statement_timeout='5s'"))
            if args.attention:
                print(attention(db, args.warning_days, args.rotation_days, args.offset))
                return 0
            with redis_client_from_url(get_settings().redis_url) as broker:
                output = metrics(db, broker, args.deployment, args.warning_days, args.rotation_days)
        sys.stdout.write(output)
    except Exception as error:
        parser.exit(1, f"Metrics unavailable ({type(error).__name__})\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
