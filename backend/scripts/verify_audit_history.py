"""Verify retained rows and append an independently authenticated off-host checkpoint."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection


class IntegrityError(ValueError):
    pass


_CHECK = """
WITH records AS (
    SELECT event_id, after_hash, before_hash,
           lag(after_hash) OVER (PARTITION BY event_id ORDER BY position) AS previous,
           lead(position) OVER (PARTITION BY event_id ORDER BY position) IS NULL AS latest
    FROM threatlens_audit.history
), current_events AS (
    SELECT event_id, after_hash FROM records WHERE latest AND after_hash IS NOT NULL
)
SELECT EXISTS (SELECT FROM records WHERE before_hash IS DISTINCT FROM previous)
 OR EXISTS (SELECT FROM current_events h FULL JOIN public.audit_logs a ON h.event_id = a.id
            WHERE h.event_id IS NULL OR a.id IS NULL
               OR h.after_hash IS DISTINCT FROM threatlens_audit.digest_event(a))
 OR NOT EXISTS (SELECT FROM pg_trigger
            WHERE tgrelid = 'public.audit_logs'::regclass AND tgname = 'audit_history'
              AND tgfoid = 'threatlens_audit.record_change()'::regprocedure
              AND tgenabled IN ('O', 'A'))
"""

_STREAM = """
SELECT position, operation, event_id, extract(epoch FROM observed_at)::text,
       encode(before_hash,'hex'), encode(after_hash,'hex')
FROM threatlens_audit.history WHERE position <= :end ORDER BY position
"""


def canonical(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def authenticate(key: bytes, entry: dict[str, object]) -> str:
    return hmac.digest(key, b"ThreatLens audit checkpoint v1\0" + canonical(entry), "sha256").hex()


def cutoff(db: Connection) -> int:
    # Block only ledger writes while resolving outstanding sequence allocations.
    # No lock on application rows. A failed barrier never advances the checkpoint.
    db.execute(text("SET LOCAL lock_timeout='2s'"))
    db.execute(text("LOCK TABLE threatlens_audit.history IN SHARE MODE"))
    return int(db.execute(text("SELECT coalesce(max(position),0) FROM threatlens_audit.history")).scalar_one())


def checkpoint(db: Connection, key: bytes, deployment: str, end: int,
               previous: dict[str, object] | None) -> dict[str, object]:
    if len(key) < 32 or not deployment:
        raise IntegrityError("Missing deployment or short audit key")
    start = 0
    if previous is not None:
        signed = dict(previous)
        signature = signed.pop("mac", None)
        if (not isinstance(signature, str) or not hmac.compare_digest(signature, authenticate(key, signed))
                or signed.get("deployment") != deployment or signed.get("version") != 1):
            raise IntegrityError("Checkpoint authentication failed")
        position = signed["position"]
        if type(position) is not int or not 0 <= position <= end:
            raise IntegrityError("Audit history rolled back")
        start = position
    if db.scalar(text(_CHECK)):
        raise IntegrityError("Audit history, trigger or current records disagree")
    digest = hashlib.sha256()
    prefix = digest.hexdigest()
    changes = {"BASELINE": 0, "INSERT": 0, "UPDATE": 0, "DELETE": 0}
    last = 0
    with db.execute(text(_STREAM).execution_options(yield_per=1000), {"end": end}) as rows:
        for index, operation, identity, instant, before, after in rows:
            digest.update(canonical([index, operation, str(identity), instant, before, after]) + b"\n")
            if index == start:
                prefix = digest.hexdigest()
            if index > start:
                changes[operation] += 1
            last = index
    if last != end or (previous is not None and previous["digest"] != prefix):
        raise IntegrityError("Previously sealed audit history changed")
    result: dict[str, object] = {
        "deployment": deployment, "version": 1, "position": end, "digest": digest.hexdigest(),
        "verified_at": datetime.now(timezone.utc).isoformat(), "changes": changes,
        "parent": previous["mac"] if previous else None,
    }
    result["mac"] = authenticate(key, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--deployment", required=True)
    parser.add_argument("--output", required=True, type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--previous", type=Path)
    source.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    try:
        info = args.key.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise IntegrityError("Key must be a private regular file")
        key = args.key.read_bytes()
        previous = json.loads(args.previous.read_bytes()) if args.previous else None
        if args.previous and not isinstance(previous, dict):
            raise IntegrityError("Missing prior checkpoint")
        engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True, connect_args={"connect_timeout": 5})
        with engine.begin() as db:
            end = cutoff(db)
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            db.execute(text("SET LOCAL statement_timeout='5min'"))
            result = checkpoint(db, key, args.deployment, end, previous)
        with os.fdopen(os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
            stream.write(canonical(result) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        print("Verified audit history", result["changes"])
    except IntegrityError as error:
        parser.exit(1, f"Integrity verification failed. {error}\n")
    except Exception as error:
        parser.exit(2, f"Audit evidence unavailable ({type(error).__name__}). No success recorded.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
