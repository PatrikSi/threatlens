from datetime import datetime, timedelta, timezone
import json
import uuid

import pytest
import redis
from sqlalchemy import text

from app.models.api_token import ApiToken
from app.models.webhook_credential import WebhookCredentialProfile
from scripts.operational_metrics import attention, metrics


def test_private_credential_review_and_rotation_monitor(db_session, seed_users):
    db = db_session.connection()
    owner = seed_users["admin"].id
    key = uuid.uuid4().hex
    for i, days in enumerate((-1, 7, 60, 1)):
        db_session.add(ApiToken(
            user_id=owner, name="canary-secret", token_hash=key + str(i),
            token_prefix=key[:8] + str(i), scopes=[],
            expires_at=datetime.now(timezone.utc) + timedelta(days=days),
            revoked_at=datetime.now(timezone.utc) if i == 3 else None,
        ))
    row = WebhookCredentialProfile(user_id=owner, name="Private", auth_type="bearer",
                                   auth_secret_encrypted="synthetic-canary")
    db_session.add(row)
    db_session.flush()
    db_session.refresh(row)
    before = row.auth_changed_at
    assert before
    row.name = "Renamed"
    db_session.flush()
    db_session.refresh(row)
    assert row.auth_changed_at == before
    row.signing_secret_encrypted = "new-signing-canary"
    db_session.flush()
    db_session.refresh(row)
    assert row.auth_changed_at == before
    signing = row.signing_changed_at
    assert signing > before
    row.auth_secret_encrypted = "different-canary"
    db_session.flush()
    db_session.refresh(row)
    assert row.auth_changed_at > before
    assert row.signing_changed_at == signing
    row.auth_secret_encrypted = None
    db_session.flush()
    db_session.refresh(row)
    assert row.auth_changed_at is None and row.signing_changed_at == signing
    review = attention(db, 14, 90, 0)
    assert "canary" not in review and key not in review
    states = [r["state"] for r in json.loads(review)["credentials"] if r["kind"] == "api_token"]
    assert states == ["expired", "expiring"]


def test_metrics_observe_redis_priority_bands_and_no_sensitive_dimensions(db_session, test_redis_url):
    db = db_session.connection()
    if not test_redis_url:
        pytest.skip("Disposable Redis unavailable")
    with redis.Redis.from_url(test_redis_url) as broker:
        try:
            broker.rpush("ai", "cannot-export")
            broker.rpush("ai\x06\x163", "cannot-export")
            output = metrics(db, broker, "staging", 14, 90)
            assert 'threatlens_redis_queue_depth{deployment="staging",queue="ai"} 2\n' in output
            assert 'kind="publication",state="rotation_due"' in output
            assert "cannot-export" not in output
            with pytest.raises(ValueError):
                metrics(db, broker, 'bad"\n', 14, 90)
            db.execute(text("SELECT 1"))
        finally:
            broker.delete("ai", "ai\x06\x163")
