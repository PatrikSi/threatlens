import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.services.audit import record_audit
from scripts.verify_audit_history import IntegrityError, checkpoint, cutoff


def test_audit_history_protects_mutations_retention_and_checkpoint(db_session):
    db = db_session.connection()
    key = os.urandom(32)
    baseline = checkpoint(db, key, "local", cutoff(db), None)
    event = record_audit(db_session, actor_user_id=None, resource_type="test",
                         action="changes", metadata={"marker": "private canary"})
    db.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
    first = checkpoint(db, key, "local", cutoff(db), baseline)
    assert first["changes"]["INSERT"] == 1
    assert "private canary" not in repr(first)
    with pytest.raises(DBAPIError, match="protected audit"), db.begin_nested():
        db.execute(text("UPDATE audit_logs SET success=false WHERE id=:id"), {"id": event.id})
    with pytest.raises(DBAPIError, match="protected audit"), db.begin_nested():
        db.execute(text("""UPDATE audit_logs SET metadata_json = metadata_json ||
                         jsonb_build_object('provider_io_state', 'sent') WHERE id=:id"""), {"id": event.id})
    receipt = record_audit(
        db_session, actor_user_id=None, resource_type="test", action="data_policy.egress.would_deny",
        metadata={"surface": "ai_provider.external_io", "provider_io_state": "ambiguous",
                  "provider_attempt_count_reserved": 1},
    )
    _reject_receipt(db, receipt.id, {"provider_io_state": "not_sent", "request_served": False})
    receipt.metadata_json = {**receipt.metadata_json, "provider_io_state": "sent",
                             "request_served": True, "provider_attempt_count_reserved": 2}
    db_session.flush()
    for update in ({"request_served": False}, {"provider_attempt_count_reserved": 1},
                   {"provider_attempt_count_reserved": "3"}, {"provider_attempt_count_reserved": 2.5}):
        _reject_receipt(db, receipt.id, update)
    db_session.delete(event)
    db_session.flush()
    final = checkpoint(db, key, "local", cutoff(db), first)
    assert final["changes"]["UPDATE"] == final["changes"]["DELETE"] == 1
    for previous in [{**final, "position": 0}, {**final, "digest": "other"}]:
        with pytest.raises(IntegrityError, match="authentication"):
            checkpoint(db, key, "local", cutoff(db), previous)
    with pytest.raises(IntegrityError, match="authentication"):
        checkpoint(db, key, "other", cutoff(db), final)
    with db.begin_nested() as savepoint:
        db.execute(text("UPDATE threatlens_audit.history SET observed_at=now() - interval '1 day'"))
        with pytest.raises(IntegrityError, match="sealed"):
            checkpoint(db, key, "local", cutoff(db), final)
        savepoint.rollback()
    db.execute(text("DELETE FROM threatlens_audit.history WHERE position=:last"), {"last": final["position"]})
    with pytest.raises(IntegrityError, match="rolled back"):
        checkpoint(db, key, "local", cutoff(db), final)


def _reject_receipt(db, identifier, patch):
    import json
    with pytest.raises(DBAPIError, match="protected audit"), db.begin_nested():
        db.execute(text("""UPDATE audit_logs SET metadata_json = metadata_json ||
                         cast(:patch AS jsonb) WHERE id=:id"""),
                   {"id": identifier, "patch": json.dumps(patch)})


def test_limited_writer_and_disabled_trigger(db_session):
    db = db_session.connection()
    role = f"audit_writer_{uuid.uuid4().hex}"
    db.execute(text(f'CREATE ROLE "{role}" NOLOGIN'))
    db.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"'))
    db.execute(text(f'SET LOCAL ROLE "{role}"'))
    identifier = uuid.uuid4()
    db.execute(text("""INSERT INTO audit_logs(id, action, resource_type, metadata_json, success)
                       VALUES (:id, 'write', 'test', '{}', true)"""), {"id": identifier})
    with pytest.raises(ProgrammingError), db.begin_nested():
        db.execute(text("DELETE FROM threatlens_audit.history"))
    db.execute(text("RESET ROLE"))
    key = os.urandom(32)
    seal = checkpoint(db, key, "test", cutoff(db), None)
    db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER audit_history"))
    with pytest.raises(IntegrityError, match="disagree"):
        checkpoint(db, key, "test", cutoff(db), seal)
    db.execute(text("UPDATE audit_logs SET success=false WHERE id=:id"), {"id": identifier})
    db.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER audit_history"))
    with pytest.raises(IntegrityError, match="disagree"):
        checkpoint(db, key, "test", cutoff(db), seal)


def test_legacy_ai_lineage_can_tighten_but_cannot_be_removed(db_session):
    db = db_session.connection()
    event = record_audit(db_session, actor_user_id=None, resource_type="ai_provider",
                         action="ai.provider.update", data_access_governed=False)
    db_session.refresh(event)
    assert event.data_access_governed
    assert list(db.scalars(text("""SELECT operation FROM threatlens_audit.history
        WHERE event_id=:id ORDER BY position"""), {"id": event.id})) == ["INSERT", "UPDATE"]
    checkpoint(db, os.urandom(32), "local", cutoff(db), None)
    with pytest.raises(DBAPIError, match="audit data-access snapshots are immutable"), db.begin_nested():
        db.execute(text("UPDATE audit_logs SET data_access_governed=false WHERE id=:id"), {"id": event.id})
