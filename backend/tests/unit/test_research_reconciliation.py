"""Maintenance selection must reach native research recovery after worker loss."""

from datetime import datetime, timedelta, timezone
import json
import uuid

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.models.ai_provider_attempt_receipt import AIProviderAttemptReceipt
from app.models.ai_task_run import AITaskRun
from app.models.ai_workflow import AIWorkflowDispatch
from app.models.research import ResearchRun, ResearchSession, ResearchStep
from app.models.user import User
from app.schemas.research import ResearchRunCreate
from app.services import ai_integration, ai_ops, research_runtime
from app.services.ai_provider_client import AIIntegrationError
from app.services.authorization import authorization_context_for_user
from app.services.data_access_policy import data_access_context_for_authorization
from app.services.report_command_authority import capture_report_command_authority
from app.services.research_service import accept_run
from app.services.secret_storage import encrypt_json
from tests.unit.test_research_runtime import (
    _decisions,
    _provider,
    _start,
    research_case as research_case,
)


def _maintenance_at(monkeypatch, instant):
    class MaintenanceClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(ai_ops, "datetime", MaintenanceClock)


def _reconcile(db, *, snapshot_available=True):
    return ai_ops._reconcile_stale_ai_runs(
        db,
        snapshot_available=snapshot_available,
        workers=[],
        active_tasks=[],
        reserved_tasks=[],
        scheduled_tasks=[],
    )


def _submit_next_run_in_same_session(db, case):
    user = db.get(User, case["run"].owner_user_id)
    authorization = authorization_context_for_user(
        db, user, credential_scopes=case["token"].scopes
    )
    access = data_access_context_for_authorization(db, authorization)
    authority = capture_report_command_authority(
        db,
        authorization=authorization,
        data_access=access,
        credential_kind="api_token",
        credential_id=case["token"].id,
        required_permissions=("read:research", "write:research", "read:items"),
    )
    session = db.get(ResearchSession, case["run"].session_id)
    return accept_run(
        db,
        user=user,
        session_id=session.id,
        payload=ResearchRunCreate(
            expected_revision=session.revision,
            question="Start a separately accepted run after maintenance settles the lost worker.",
            scope={"item_ids": [case["item"].id]},
        ),
        authority=authority,
        data_access=access,
        idempotency_key=uuid.uuid4().hex,
    )


def test_maintenance_recovers_saved_research_planner_without_repeating_paid_io(
    db_session, research_case, monkeypatch
):
    _start(db_session, research_case)
    calls = _provider(monkeypatch, _decisions(research_case))
    execute = research_runtime.execute_research_tool

    def lost(*_args, **_kwargs):
        raise RuntimeError("Synthetic worker loss before the selected internal read.")

    monkeypatch.setattr(research_runtime, "execute_research_tool", lost)
    with pytest.raises(RuntimeError, match="Synthetic worker loss"):
        research_runtime.generate_research_run(
            db_session, task_run_id=research_case["task_id"]
        )
    db_session.rollback()
    task = db_session.get(AITaskRun, research_case["task_id"])
    maintenance_at = task.updated_at + timedelta(seconds=90)
    assert research_case["run"].created_at <= task.started_at < maintenance_at
    assert task.updated_at < maintenance_at < research_case["run"].deadline_at
    _maintenance_at(monkeypatch, maintenance_at)
    old_delivery = task.celery_task_id
    first_step = db_session.scalar(select(ResearchStep).where(
        ResearchStep.run_id == research_case["run"].id, ResearchStep.position == 1
    ))
    old_fingerprint = first_step.request_digest
    assert len(calls) == 1

    _reconcile(db_session)

    assert task.status == research_case["run"].status == "queued"
    assert task.celery_task_id != old_delivery
    dispatch = db_session.get(AIWorkflowDispatch, task.id)
    assert dispatch.state == "pending" and dispatch.delivery_id == task.celery_task_id
    assert len(calls) == 1
    monkeypatch.setattr(research_runtime, "execute_research_tool", execute)
    ai_ops.start_ai_task_run(
        db_session, run_id=task.id, celery_task_id=task.celery_task_id
    )
    db_session.commit()
    assert research_runtime.generate_research_run(
        db_session, task_run_id=task.id
    ) == {"status": "ready"}
    assert len(calls) == 2  # Reuse the saved first decision; request only the answer.
    assert first_step.request_digest == old_fingerprint
    assert research_case["run"].tool_calls == 1


def test_maintenance_blocks_ambiguous_research_and_releases_session_intake(
    db_session, research_case, monkeypatch
):
    _start(db_session, research_case)
    calls = []

    def uncertain(*_args, **_kwargs):
        calls.append(True)
        raise AIIntegrationError(
            "Synthetic unknown provider outcome.",
            retryable=False,
            provider_io_outcome="ambiguous",
        )

    monkeypatch.setattr(ai_integration, "_call_ai_json", uncertain)
    with pytest.raises(AIIntegrationError):
        research_runtime.generate_research_run(
            db_session, task_run_id=research_case["task_id"]
        )
    db_session.rollback()
    task = db_session.get(AITaskRun, research_case["task_id"])
    maintenance_at = task.updated_at + timedelta(seconds=90)
    assert task.updated_at < maintenance_at < research_case["run"].deadline_at
    _maintenance_at(monkeypatch, maintenance_at)
    receipt = db_session.scalar(select(AIProviderAttemptReceipt).where(
        AIProviderAttemptReceipt.task_run_id_snapshot == task.id
    ))
    assert receipt.state == "ambiguous"

    assert _reconcile(db_session) == 1

    assert task.status == "error" and research_case["run"].status == "blocked"
    assert research_case["run"].error_code == "research_provider_recovery_blocked"
    assert receipt.state == "ambiguous" and len(calls) == 1
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"
    replacement = _submit_next_run_in_same_session(db_session, research_case)
    assert replacement.status == "queued" and replacement.id != research_case["run"].id


def test_maintenance_finishes_cancellation_after_research_worker_disappears(
    db_session, research_case, monkeypatch
):
    _start(db_session, research_case)
    task = db_session.get(AITaskRun, research_case["task_id"])
    task.metadata_json = {
        **task.metadata_json,
        "cancel_requested_at": datetime.now(timezone.utc).isoformat(),
    }
    research_case["run"].cancel_requested = True
    db_session.commit()
    maintenance_at = task.updated_at + timedelta(seconds=90)
    assert maintenance_at < research_case["run"].deadline_at
    _maintenance_at(monkeypatch, maintenance_at)
    calls = _provider(monkeypatch, [])

    assert _reconcile(db_session) == 1

    assert task.status == "skipped" and task.reason == "canceled"
    assert research_case["run"].status == "canceled"
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"
    assert not calls


def test_maintenance_terminalizes_a_failed_nonretryable_research_receipt(
    db_session, research_case, monkeypatch
):
    _start(db_session, research_case)
    calls = []

    def failed(*_args, **_kwargs):
        calls.append(True)
        raise AIIntegrationError(
            "Synthetic nonretryable pre-send rejection.",
            retryable=False, provider_io_outcome="not_sent",
        )

    monkeypatch.setattr(ai_integration, "_call_ai_json", failed)
    with pytest.raises(AIIntegrationError):
        research_runtime.generate_research_run(db_session, task_run_id=research_case["task_id"])
    db_session.rollback()
    task = db_session.get(AITaskRun, research_case["task_id"])
    receipt = db_session.scalar(select(AIProviderAttemptReceipt).where(
        AIProviderAttemptReceipt.task_run_id_snapshot == task.id
    ))
    assert receipt.state == "failed" and receipt.retryable is False
    _maintenance_at(monkeypatch, task.updated_at + timedelta(seconds=90))
    assert _reconcile(db_session) == 1
    assert task.status == "error" and research_case["run"].status == "blocked"
    assert research_case["run"].error_code == "research_provider_recovery_blocked"
    assert receipt.state == "failed" and receipt.retryable is False and len(calls) == 1


def test_unknown_snapshot_does_not_replay_research_but_expiry_releases_intake(
    db_session, research_case, monkeypatch
):
    _start(db_session, research_case)
    task = db_session.get(AITaskRun, research_case["task_id"])
    delivery = task.celery_task_id
    native_status = research_case["run"].status
    _maintenance_at(monkeypatch, task.updated_at + timedelta(seconds=90))
    calls = _provider(monkeypatch, [])
    assert _reconcile(db_session, snapshot_available=False) == 0
    assert task.status == "running" and research_case["run"].status == native_status
    assert task.celery_task_id == delivery
    _maintenance_at(monkeypatch, research_case["run"].deadline_at + timedelta(seconds=1))
    assert _reconcile(db_session, snapshot_available=False) == 1
    assert task.status == "error" and research_case["run"].status == "blocked"
    assert research_case["run"].error_code == "research_deadline_exceeded"
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"
    assert _submit_next_run_in_same_session(db_session, research_case).status == "queued"
    assert not calls


@pytest.mark.parametrize("running", [False, True])
def test_deadline_expiry_settles_without_an_ai_consumer_or_live_snapshot(
    db_session, research_case, monkeypatch, running
):
    if running:
        _start(db_session, research_case)
    task = db_session.get(AITaskRun, research_case["task_id"])
    _maintenance_at(monkeypatch, research_case["run"].deadline_at + timedelta(seconds=1))
    calls = _provider(monkeypatch, [])
    assert _reconcile(db_session, snapshot_available=False) == 1
    assert task.status == "error" and research_case["run"].status == "blocked"
    assert task.reason == research_case["run"].error_code == "research_deadline_exceeded"
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"
    assert _submit_next_run_in_same_session(db_session, research_case).status == "queued"
    assert not calls


def test_complete_live_snapshot_protects_a_running_research_delivery(
    db_session, research_case, monkeypatch
):
    _start(db_session, research_case)
    task = db_session.get(AITaskRun, research_case["task_id"])
    native_status = research_case["run"].status
    _maintenance_at(monkeypatch, task.updated_at + timedelta(seconds=90))
    from app.schemas.ai import AILiveTaskResponse

    live = AILiveTaskResponse(
        worker_name="synthetic-worker", celery_task_id=task.celery_task_id,
        task_name="research", state="active", run_id=task.id,
    )
    assert ai_ops._reconcile_stale_ai_runs(
        db_session, snapshot_available=True, workers=["synthetic-worker"],
        active_tasks=[live], reserved_tasks=[], scheduled_tasks=[],
    ) == 0
    assert task.status == "running" and research_case["run"].status == native_status


def test_research_without_an_accepted_deadline_fails_closed_in_maintenance(
    db_session, research_case, monkeypatch
):
    research_case["run"].deadline_at = None
    db_session.commit()
    calls = _provider(monkeypatch, [])
    assert _reconcile(db_session, snapshot_available=False) == 1
    assert research_case["run"].status == "blocked"
    assert research_case["run"].error_code == "research_deadline_missing"
    assert not calls


@pytest.mark.parametrize("faux_wrapper", [False, True])
def test_terminal_maintenance_does_not_launder_unencrypted_run_payload(
    db_session, research_case, monkeypatch, faux_wrapper
):
    imported = {"question": "Untrusted imported plaintext", "answer_markdown": "Imported answer"}
    stored = {"_threatlens_encrypted": json.dumps(imported)} if faux_wrapper else imported
    research_case["run"].payload_encrypted = stored
    db_session.commit()
    _maintenance_at(monkeypatch, research_case["run"].deadline_at + timedelta(seconds=1))
    assert _reconcile(db_session, snapshot_available=False) == 1
    assert research_case["run"].status == "blocked"
    assert research_case["run"].payload_encrypted == stored


@pytest.mark.parametrize("held_row", ["task", "native"])
def test_expiry_skips_another_sessions_paid_io_ownership_lock(database_engine, held_row):
    owner_id, session_id, task_id, run_id = [uuid.uuid4() for _ in range(4)]
    now = datetime.now(timezone.utc)
    artifact = encrypt_json({"completion": "Retained synthetic paid response"})
    with Session(database_engine) as seed:
        seed.add(User(
            id=owner_id, email=f"research-lock-{owner_id}@example.test",
            password_hash="!", role="analyst", is_active=True, is_approved=True,
        ))
        seed.flush()
        seed.add(ResearchSession(
            id=session_id, owner_user_id=owner_id, title="Owned lock regression",
            request_key_hash=uuid.uuid4().hex, request_digest="f" * 64,
        ))
        seed.add(AITaskRun(
            id=task_id, task_type="research", trigger_source="manual", status="running",
            actor_user_id=owner_id, celery_task_id="owned-lock-delivery",
            metadata_json={"research_run_id": str(run_id)},
        ))
        seed.flush()
        seed.add(ResearchRun(
            id=run_id, session_id=session_id, owner_user_id=owner_id,
            ai_task_run_id=task_id, status="running", deadline_at=now - timedelta(seconds=1),
            created_at=now - timedelta(minutes=6), started_at=now - timedelta(minutes=5),
            request_key_hash=uuid.uuid4().hex, request_digest="e" * 64,
            authorization_encrypted=encrypt_json({}), source_encrypted=encrypt_json([]),
            payload_encrypted=encrypt_json({"answer_markdown": None}),
        ))
        seed.flush()
        seed.add(ResearchStep(
            run_id=run_id, position=1, tool="planner", status="planned",
            request_digest="a" * 64, payload_encrypted=artifact,
        ))
        seed.commit()
    try:
        with Session(database_engine) as provider, Session(database_engine) as maintenance:
            model, identity = (AITaskRun, task_id) if held_row == "task" else (ResearchRun, run_id)
            provider.scalar(select(model).where(model.id == identity).with_for_update())
            maintenance.execute(text("SET LOCAL lock_timeout = '500ms'"))
            assert _reconcile(maintenance, snapshot_available=False) == 0
            native = maintenance.get(ResearchRun, run_id)
            assert native.status == "running" and maintenance.get(AITaskRun, task_id).finished_at is None
            step = maintenance.scalar(select(ResearchStep).where(ResearchStep.run_id == run_id))
            assert step.payload_encrypted == artifact
            maintenance.rollback()
            provider.rollback()
            assert _reconcile(maintenance, snapshot_available=False) == 1
            assert maintenance.get(ResearchRun, run_id).status == "blocked"
    finally:
        with Session(database_engine) as cleanup:
            cleanup.execute(delete(ResearchSession).where(ResearchSession.id == session_id))
            cleanup.execute(delete(AITaskRun).where(AITaskRun.id == task_id))
            cleanup.execute(delete(User).where(User.id == owner_id))
            cleanup.commit()
