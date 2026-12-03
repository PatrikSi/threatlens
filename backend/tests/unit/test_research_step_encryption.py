"""Mandatory encrypted step state at worker, replay and recovery boundaries."""

from copy import deepcopy
import json

import pytest
from sqlalchemy import select

from app.models.ai_task_run import AITaskRun
from app.models.research import ResearchStep
from app.services import research_provider, research_runtime
from app.services.ai_provider_client import AICompletionResult, AIIntegrationError
from app.services.ai_workflow_recovery import recover_stale_workflow
from app.services.secret_storage import decrypt_json, encrypt_json
from tests.unit.test_research_runtime import (
    _decisions, _provider, _start, research_case as research_case,
)


def _interrupted_reservation(db, case, monkeypatch):
    _start(db, case)
    with monkeypatch.context() as patch:
        def interrupted(*_args, **_kwargs):
            raise KeyboardInterrupt("Synthetic loss before provider I/O")
        patch.setattr(research_runtime, "request_ai_json_with_usage", interrupted)
        with pytest.raises(KeyboardInterrupt):
            research_runtime.generate_research_run(db, task_run_id=case["task_id"])
    db.rollback()
    step = db.scalar(select(ResearchStep).where(ResearchStep.run_id == case["run"].id))
    assert step.status == "reserved"
    return step, decrypt_json(step.payload_encrypted)


def _untrusted_payload(saved, kind):
    if kind == "raw":
        return deepcopy(saved)
    if kind == "faux_encrypted":
        return {"_threatlens_encrypted": json.dumps(saved)}
    if kind == "encrypted_nonobject":
        return encrypt_json([])
    if kind == "invalid_ciphertext":
        return {"_threatlens_encrypted": "enc:v1:invalid-token"}
    raise AssertionError(kind)


def _completion():
    return AICompletionResult(
        payload={"action": "answer", "answer_markdown": "Selected evidence supports a limited finding [S1]."},
        provider="openai_compatible", model="synthetic-research-model",
        latency_ms=3, prompt_tokens=300, completion_tokens=100, total_tokens=400,
    )


@pytest.mark.parametrize("kind", ["raw", "faux_encrypted", "encrypted_nonobject", "invalid_ciphertext"])
def test_worker_rejects_untrusted_reservation_before_provider_io(db_session, research_case, monkeypatch, kind):
    step, saved = _interrupted_reservation(db_session, research_case, monkeypatch)
    original = _untrusted_payload(saved, kind)
    step.payload_encrypted = original
    db_session.commit()
    calls = _provider(monkeypatch, _decisions(research_case))
    with pytest.raises(AIIntegrationError) as rejected:
        research_runtime.generate_research_run(db_session, task_run_id=research_case["task_id"])
    assert rejected.value.retryable is False
    assert calls == []
    assert step.payload_encrypted == original


@pytest.mark.parametrize("kind", ["raw", "faux_encrypted"])
def test_worker_rejects_untrusted_completed_tool_before_forwarding_result(db_session, research_case, monkeypatch, kind):
    _start(db_session, research_case)
    calls = _provider(monkeypatch, _decisions(research_case))
    request = research_runtime.request_ai_json_with_usage
    with monkeypatch.context() as patch:
        def interrupted(*args, **kwargs):
            if calls:
                raise KeyboardInterrupt("Synthetic loss after completed evidence tool")
            return request(*args, **kwargs)
        patch.setattr(research_runtime, "request_ai_json_with_usage", interrupted)
        with pytest.raises(KeyboardInterrupt):
            research_runtime.generate_research_run(db_session, task_run_id=research_case["task_id"])
    db_session.rollback()
    step = db_session.scalar(select(ResearchStep).where(
        ResearchStep.run_id == research_case["run"].id, ResearchStep.position == 1,
    ))
    assert step.status == "complete" and len(calls) == 1
    original = _untrusted_payload(decrypt_json(step.payload_encrypted), kind)
    step.payload_encrypted = original
    db_session.commit()
    with pytest.raises(AIIntegrationError):
        research_runtime.generate_research_run(db_session, task_run_id=research_case["task_id"])
    assert len(calls) == 1
    assert step.payload_encrypted == original


@pytest.mark.parametrize("kind", ["raw", "faux_encrypted", "encrypted_nonobject", "invalid_ciphertext"])
@pytest.mark.parametrize("operation", ["authorize", "load", "store", "fingerprints"])
def test_provider_boundaries_reject_untrusted_step_state(db_session, research_case, monkeypatch, kind, operation):
    step, saved = _interrupted_reservation(db_session, research_case, monkeypatch)
    completion = _completion()
    if operation in {"load", "fingerprints"}:
        saved["completion"] = {field: getattr(completion, field) for field in research_provider.COMPLETION_FIELDS}
        saved["plan"] = completion.payload
    original = _untrusted_payload(saved, kind)
    step.payload_encrypted = original
    db_session.commit()
    with pytest.raises(AIIntegrationError) as rejected:
        if operation == "authorize":
            research_provider.authorize_research_provider_io(
                db_session, task_run_id=research_case["task_id"], feature_type="research",
                item_id=None, daily_brief_id=None, report_id=None, request_fingerprint=step.request_digest,
            )
        elif operation == "fingerprints":
            research_provider.research_checkpointed_fingerprints(db_session, research_case["run"])
        else:
            function = (research_provider.load_research_stage_completion if operation == "load"
                        else research_provider.store_research_stage_completion)
            function(
                db_session, task_run_id=research_case["task_id"], operation_scope="research:1",
                request_fingerprint=step.request_digest,
                **({"completion": completion} if operation == "store" else {}),
            )
    assert rejected.value.retryable is False
    assert step.payload_encrypted == original


@pytest.mark.parametrize("kind", ["raw", "faux_encrypted", "encrypted_nonobject", "invalid_ciphertext"])
def test_recovery_blocks_untrusted_step_without_requeue_or_rewrapping(db_session, research_case, monkeypatch, kind):
    step, saved = _interrupted_reservation(db_session, research_case, monkeypatch)
    original = _untrusted_payload(saved, kind)
    step.payload_encrypted = original
    db_session.commit()
    task = db_session.get(AITaskRun, research_case["task_id"])
    assert recover_stale_workflow(db_session, task) == "finished"
    db_session.commit()
    assert task.status == "error" and task.reason == "research_resource_unavailable"
    assert research_case["run"].status in {"blocked", "error"}
    assert step.payload_encrypted == original


@pytest.mark.parametrize("kind", ["raw", "faux_encrypted", "encrypted_nonobject", "invalid_ciphertext"])
def test_terminal_step_bookkeeping_preserves_unreadable_original(db_session, research_case, monkeypatch, kind):
    step, saved = _interrupted_reservation(db_session, research_case, monkeypatch)
    original = _untrusted_payload(saved, kind)
    step.payload_encrypted = original
    db_session.commit()
    research_provider.settle_research_steps(
        db_session, run_id=research_case["run"].id, status="blocked",
        code="research_resource_unavailable", message="The saved checkpoint is unavailable.",
    )
    db_session.commit()
    assert step.status == "blocked" and step.error_code == "research_resource_unavailable"
    assert step.payload_encrypted == original


def test_valid_encrypted_terminal_step_retains_paid_completion(db_session, research_case, monkeypatch):
    step, saved = _interrupted_reservation(db_session, research_case, monkeypatch)
    completion = _completion()
    saved["completion"] = {field: getattr(completion, field) for field in research_provider.COMPLETION_FIELDS}
    step.payload_encrypted = encrypt_json(saved)
    db_session.commit()
    research_provider.settle_research_steps(
        db_session, run_id=research_case["run"].id, status="canceled",
        code="research_canceled", message="Research was canceled.",
    )
    db_session.commit()
    settled = decrypt_json(step.payload_encrypted)
    assert settled["completion"] == saved["completion"]
    assert settled["output_summary"] == "Research was canceled."
