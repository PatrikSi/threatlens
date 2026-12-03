"""Synthetic provider tests over real durable research/receipt database state."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import uuid

import pytest
from sqlalchemy import select
from starlette.exceptions import HTTPException

from app.core.config import get_settings
from app.models.ai_provider_attempt_receipt import AIProviderAttemptReceipt
from app.models.ai_task_run import AITaskRun
from app.models.ai_usage_event import AIUsageEvent
from app.models.audit_log import AuditLog
from app.models.ai_workflow import AIWorkflowDispatch
from app.models.research import ResearchRun, ResearchStep
from app.models.research import ResearchConnector, ResearchConnectorTool
from app.schemas.research import ResearchRunCreate, ResearchSessionCreate
from app.services import ai_config, ai_integration, ai_ops, research_runtime
from app.services.ai_egress_data_policy import AIEgressPolicyError
from app.services.ai_execution_ownership import AIExecutionSuperseded, _Execution, _execution
from app.services.ai_provider_client import AICompletionResult
from app.services.ai_provider_client import AIIntegrationError
from app.services.ai_task_cancellation import reconcile_canceled_ai_tasks
from app.services.ai_workflow_recovery import adopt_legacy_workflows, recover_stale_workflow
from app.services.authorization import authorization_context_for_user
from app.services.data_access_policy import data_access_context_for_authorization
from app.services.export_job_access import ExportJobAccessDenied
from app.services.report_command_authority import capture_report_command_authority
from app.services.research_access import payload_for_run, save_payload
from app.services.research_access import digest
from app.services.research_runtime import ResearchRunStopped, generate_research_run, research_checkpoint
from app.services.research_service import accept_run, create_session
from app.services.research_tools import ResearchToolError, execute_research_tool
from app.services.research_tools import research_tool_catalog
from app.services.mcp_read_service import tool_input_schema
from app.services.secret_storage import decrypt_json
from app.tasks import research_tasks
from tests.integration.test_mcp_read_service import _item
from tests.unit.test_report_command_authority import _token_authority
from tests.unit.test_report_commands import command_context as command_context, _queue


@pytest.fixture
def research_case(db_session, seed_users, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "research_enabled", True)
    monkeypatch.setattr(settings, "ai_enabled", True)
    active = replace(
        ai_config.load_active_ai_settings(db_session), ai_enabled=True, ai_configured=True,
        base_url="https://synthetic-provider.test/v1", model="synthetic-research-model",
        request_max_retries=0, request_timeout_seconds=15,
    )
    monkeypatch.setattr(ai_config, "load_active_ai_settings", lambda *_args, **_kwargs: active)
    monkeypatch.setattr(research_runtime, "load_active_ai_settings", lambda *_args, **_kwargs: active)
    user = seed_users["analyst"]
    item = _item(db_session, text="Observed defensive evidence in the selected article.")
    token, _, _ = _token_authority(
        db_session, user, scopes=["read:research", "write:research", "read:items", "read:reports", "write:reports"],
    )
    authorization = authorization_context_for_user(db_session, user, credential_scopes=token.scopes)
    access = data_access_context_for_authorization(db_session, authorization)
    authority = capture_report_command_authority(
        db_session, authorization=authorization, data_access=access,
        credential_kind="api_token", credential_id=token.id,
        required_permissions=("read:research", "write:research", "read:items"),
    )
    session = create_session(
        db_session, user=user, payload=ResearchSessionCreate(title="Synthetic research"),
        idempotency_key="synthetic-session",
    )
    run = accept_run(
        db_session, user=user, session_id=session.id,
        payload=ResearchRunCreate(
            expected_revision=session.revision, question="What does the selected evidence establish?",
            scope={"item_ids": [item.id]},
            budget={"max_steps": 4, "max_sources": 3, "max_tokens": 16000, "max_elapsed_seconds": 300},
        ),
        authority=authority, data_access=access, idempotency_key="synthetic-run",
    )
    db_session.commit()
    return {"run": run, "task_id": run.ai_task_run_id, "item": item, "token": token, "active": active}


def _start(db, case):
    task = ai_ops.start_ai_task_run(db, run_id=case["task_id"], celery_task_id="synthetic-delivery", worker_name="synthetic-worker")
    db.commit()
    assert task.status == "running"


def _provider(monkeypatch, decisions):
    calls = []

    def call(active, *, messages, **_kwargs):
        calls.append(messages)
        payload = decisions.pop(0)
        return AICompletionResult(
            payload=payload, provider="openai_compatible", model=active.model,
            latency_ms=3, prompt_tokens=300, completion_tokens=100, total_tokens=400,
        )
    monkeypatch.setattr(ai_integration, "_call_ai_json", call)
    return calls


def _decisions(case):
    return [
        {"action": "tool", "tool": "get_article_evidence", "arguments": {"item_id": str(case["item"].id), "text_limit": 1000}},
        {"action": "answer", "answer_markdown": "The selected source records observed defensive evidence [S1]. Coverage is limited to this selection."},
    ]


def test_native_tool_loop_commits_cited_answer_usage_and_atomic_planner_artifacts(db_session, research_case, monkeypatch):
    _start(db_session, research_case)
    calls = _provider(monkeypatch, _decisions(research_case))
    assert generate_research_run(db_session, task_run_id=research_case["task_id"]) == {"status": "ready"}
    run = db_session.get(ResearchRun, research_case["run"].id)
    task = db_session.get(AITaskRun, research_case["task_id"])
    payload = payload_for_run(run)
    assert run.status == task.status == "ready"
    assert "[S1]" in payload["answer_markdown"]
    assert payload["evidence"][0]["item_id"] == str(research_case["item"].id)
    assert payload["evidence"][0]["quote"] == "Observed defensive evidence in the selected article."
    assert 0 < run.tokens_reserved <= payload["budget"]["max_tokens"]
    assert run.tool_calls == 1 and len(calls) == 2
    previous = json.loads(calls[1][-1]["content"])["previous_tool_result"]
    assert previous["tool"] == "get_article_evidence"
    assert previous["result"]["data"]["source_revision"] == payload["evidence"][0]["source_revision"]
    assert "next_cursor" in previous["result"]
    steps = list(db_session.scalars(select(ResearchStep).where(ResearchStep.run_id == run.id).order_by(ResearchStep.position)))
    assert [step.status for step in steps] == ["complete", "complete"]
    assert [step.tool for step in steps] == ["get_article_evidence", "answer"]
    receipts = list(db_session.scalars(select(AIProviderAttemptReceipt).where(AIProviderAttemptReceipt.task_run_id_snapshot == task.id)))
    assert len(receipts) == 2 and {row.state for row in receipts} == {"succeeded"}
    assert {row.resource_id for row in receipts} == {run.id}
    assert {row.resource_type for row in receipts} == {"research_run"}
    assert len(list(db_session.scalars(select(AIUsageEvent).where(AIUsageEvent.task_run_id_snapshot == task.id)))) == 2
    assert all(decrypt_json(step.payload_encrypted)["completion"] is not None for step in steps)


def test_invalid_model_tool_name_keeps_sensitive_proposal_out_of_plaintext_metadata(db_session, research_case, monkeypatch):
    _start(db_session, research_case)
    marker = "SENSITIVE_SOURCE_DETAIL_MUST_STAY_IN_ENCRYPTED_RESEARCH_STATE"
    calls = _provider(monkeypatch, [
        {"action": "tool", "tool": marker, "arguments": {}},
    ])
    with pytest.raises(ResearchToolError) as rejected:
        generate_research_run(db_session, task_run_id=research_case["task_id"])
    assert rejected.value.code == "research_tool_not_allowed"
    db_session.rollback()
    step = db_session.scalar(select(ResearchStep).where(ResearchStep.run_id == research_case["run"].id))
    assert step.tool == "rejected_tool"
    stored_columns = {column.name: getattr(step, column.name) for column in ResearchStep.__table__.columns}
    assert marker not in json.dumps(stored_columns, default=str)
    saved = decrypt_json(step.payload_encrypted)
    assert saved["plan"]["tool"] == saved["completion"]["payload"]["tool"] == marker
    receipt = db_session.scalar(select(AIProviderAttemptReceipt).where(AIProviderAttemptReceipt.task_run_id_snapshot == research_case["task_id"]))
    assert receipt.state == "succeeded"
    assert len(calls) == 1


def test_interrupted_internal_tool_replays_paid_planner_without_new_usage_or_budget(db_session, research_case, monkeypatch):
    _start(db_session, research_case)
    calls = _provider(monkeypatch, _decisions(research_case))
    execute = research_runtime.execute_research_tool
    monkeypatch.setattr(research_runtime, "execute_research_tool", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("synthetic worker loss")))
    with pytest.raises(RuntimeError, match="synthetic worker loss"):
        generate_research_run(db_session, task_run_id=research_case["task_id"])
    db_session.rollback()
    reserved = research_case["run"].tokens_reserved
    assert len(calls) == 1 and research_case["run"].tool_calls == 1
    monkeypatch.setattr(research_runtime, "execute_research_tool", execute)
    task = db_session.get(AITaskRun, research_case["task_id"])
    assert recover_stale_workflow(db_session, task) == "guarded"
    db_session.commit()
    ai_ops.start_ai_task_run(db_session, run_id=task.id, celery_task_id=task.celery_task_id)
    db_session.commit()
    generate_research_run(db_session, task_run_id=research_case["task_id"])
    assert len(calls) == 2
    assert research_case["run"].tool_calls == 1
    first = db_session.scalar(select(ResearchStep).where(ResearchStep.run_id == research_case["run"].id, ResearchStep.position == 1))
    assert decrypt_json(first.payload_encrypted)["token_reservation"] == reserved


def test_ambiguous_provider_receipt_blocks_recovery_without_reissuing_model_call(db_session, research_case, monkeypatch):
    _start(db_session, research_case)
    calls = []

    def unknown(*_args, **_kwargs):
        calls.append(True)
        raise AIIntegrationError("Synthetic unknown transmission.", retryable=False, provider_io_outcome="ambiguous")

    monkeypatch.setattr(ai_integration, "_call_ai_json", unknown)
    with pytest.raises(AIIntegrationError):
        generate_research_run(db_session, task_run_id=research_case["task_id"])
    db_session.rollback()
    receipt = db_session.scalar(select(AIProviderAttemptReceipt).where(AIProviderAttemptReceipt.task_run_id_snapshot == research_case["task_id"]))
    assert receipt.state == "ambiguous"
    task = db_session.get(AITaskRun, research_case["task_id"])
    assert recover_stale_workflow(db_session, task) == "finished"
    db_session.commit()
    assert task.status == "error" and research_case["run"].status == "blocked"
    assert research_case["run"].error_code == "research_provider_recovery_blocked"
    assert len(calls) == 1
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"


def test_interrupted_external_tool_blocks_recovery_without_repeating_outbound_io(db_session, research_case, seed_users, monkeypatch):
    research_case = _external_case(db_session, research_case, seed_users, monkeypatch)
    identifier = str(research_case["tool"].id)
    external = f"external:{identifier}"
    _start(db_session, research_case)
    calls = _provider(monkeypatch, [{"action": "tool", "tool": external, "arguments": {"query": "synthetic"}}])
    outbound = []

    def lost(*_args, **_kwargs):
        outbound.append(True)
        raise RuntimeError("Synthetic worker loss after outbound handoff.")

    monkeypatch.setattr(research_runtime, "execute_research_tool", lost)
    with pytest.raises(RuntimeError, match="Synthetic worker loss"):
        generate_research_run(db_session, task_run_id=research_case["task_id"])
    db_session.rollback()
    task = db_session.get(AITaskRun, research_case["task_id"])
    assert recover_stale_workflow(db_session, task) == "finished"
    db_session.commit()
    assert research_case["run"].status == "blocked"
    assert research_case["run"].error_code == "research_external_outcome_unknown"
    assert len(calls) == len(outbound) == 1


@pytest.mark.parametrize("transition", ["revoked", "scope_removed", "source_changed", "deadline", "canceled"])
def test_current_authority_source_and_deadline_stop_before_paid_io(db_session, research_case, monkeypatch, transition):
    _start(db_session, research_case)
    if transition == "revoked":
        research_case["token"].revoked_at = datetime.now(timezone.utc)
    elif transition == "scope_removed":
        research_case["token"].scopes = ["read:research", "read:items"]
    elif transition == "source_changed":
        research_case["item"].classification_required_version += 1
    elif transition == "deadline":
        research_case["run"].deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    else:
        research_case["run"].cancel_requested = True
    db_session.commit()
    calls = _provider(monkeypatch, [])
    with pytest.raises((HTTPException, ExportJobAccessDenied, ResearchRunStopped, ResearchToolError)):
        generate_research_run(db_session, task_run_id=research_case["task_id"])
    assert calls == []
    assert list(db_session.scalars(select(AIProviderAttemptReceipt))) == []


def test_selected_source_scope_cannot_be_broadened_by_planner_arguments(db_session, research_case):
    _start(db_session, research_case)
    _, run, context = research_checkpoint(db_session, task_run_id=research_case["task_id"])
    outside = _item(db_session, title="Normally visible but unselected")
    with pytest.raises(ResearchToolError) as failure:
        execute_research_tool(
            db_session, run=run, context=context, payload=payload_for_run(run),
            name="get_article_evidence", arguments={"item_id": str(outside.id)},
        )
    assert failure.value.code == "research_source_not_selected"


def test_native_article_schema_limit_preserves_the_public_mcp_contract(db_session, research_case):
    _start(db_session, research_case)
    _, run, context = research_checkpoint(db_session, task_run_id=research_case["task_id"])
    tools = research_tool_catalog(db_session, context=context, payload=payload_for_run(run))
    article = next(tool for tool in tools if tool["name"] == "get_article_evidence")
    assert article["input_schema"]["properties"]["text_limit"]["maximum"] == 4000
    assert tool_input_schema("get_article_evidence")["properties"]["text_limit"]["maximum"] == 16000


def _external_case(db_session, research_case, seed_users, monkeypatch, *, result_restricted=False):
    from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
    from tests.integration.test_data_policy_read_coverage import _enable_enforcement

    restricted = _enable_enforcement(db_session, seed_users, monkeypatch)
    if result_restricted:
        from app.core.permissions import SYSTEM_ROLE_IDS
        from app.models.data_policy import DataPolicyRoleGrant, DataPolicyState
        db_session.add(DataPolicyRoleGrant(
            label_id=restricted.id, role_id=SYSTEM_ROLE_IDS["analyst"],
            granted_by_user_id=seed_users["admin"].id,
        ))
        db_session.get(DataPolicyState, 1).revision += 1
        db_session.flush()
    monkeypatch.setattr(get_settings(), "research_external_mcp_enabled", True)
    connector = ResearchConnector(
        name="Synthetic external source", endpoint="https://synthetic-source.test/mcp",
        protocol_version="2026-07-28", allowed_label_ids=[str(UNRESTRICTED_HANDLING_LABEL_ID), *([str(restricted.id)] if result_restricted else [])],
        result_handling_label_id=restricted.id if result_restricted else UNRESTRICTED_HANDLING_LABEL_ID,
        enabled=True, revision=1,
    )
    db_session.add(connector)
    db_session.flush()
    definition = {
        "name": "lookup", "description": "Synthetic approved read",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "maxLength": 200}}, "required": ["query"], "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    }
    tool = ResearchConnectorTool(
        connector_id=connector.id, name="lookup", description=definition["description"],
        input_schema=definition["inputSchema"], definition_json=definition,
        schema_digest=digest(definition), connector_revision=1,
        approval_revision=1, approved=True,
    )
    db_session.add(tool)
    db_session.flush()
    user = seed_users["analyst"]
    authorization = authorization_context_for_user(db_session, user, credential_scopes=research_case["token"].scopes)
    access = data_access_context_for_authorization(db_session, authorization)
    authority = capture_report_command_authority(
        db_session, authorization=authorization, data_access=access,
        credential_kind="api_token", credential_id=research_case["token"].id,
        required_permissions=("read:research", "write:research", "read:items"),
    )
    session = create_session(db_session, user=user, payload=ResearchSessionCreate(title="External only"), idempotency_key="external-session")
    run = accept_run(
        db_session, user=user, session_id=session.id,
        payload=ResearchRunCreate(
            expected_revision=1, question="What does the approved external source establish?",
            scope={"q": "no-local-match-" + uuid.uuid4().hex}, external_tool_ids=[tool.id],
            budget={"max_steps": 3, "max_sources": 3, "max_tokens": 16000, "max_elapsed_seconds": 300},
        ), authority=authority, data_access=access, idempotency_key="external-only-run",
    )
    db_session.commit()
    assert payload_for_run(run)["sources"] == []
    return {"run": run, "task_id": run.ai_task_run_id, "tool": tool, "connector": connector, "restricted": restricted}


def test_external_only_research_uses_approved_source_without_dummy_article(
    db_session, research_case, seed_users, monkeypatch,
):
    from app.services import research_connectors
    case = _external_case(db_session, research_case, seed_users, monkeypatch)
    run, tool = case["run"], case["tool"]
    external_calls = []

    def external(_db, *, run, tool_id, arguments):
        external_calls.append((run.id, tool_id, arguments))
        return {"data": {"finding": "Synthetic external evidence."}, "provenance": {"content_trust": "untrusted_remote_content"}}

    monkeypatch.setattr(research_connectors, "call_approved_research_tool", external)
    calls = _provider(monkeypatch, [
        {"action": "tool", "tool": f"external:{tool.id}", "arguments": {"query": "synthetic finding"}},
        {"action": "answer", "answer_markdown": "The approved external source returned a synthetic finding [S1]."},
    ])
    _start(db_session, {"task_id": run.ai_task_run_id})
    generate_research_run(db_session, task_run_id=run.ai_task_run_id)
    assert run.status == "ready"
    assert len(external_calls) == 1 and len(calls) == 2
    assert payload_for_run(run)["evidence"][0]["source_kind"] == "external_mcp"
    assert payload_for_run(run)["evidence"][0]["key"] == "S1"
    assert db_session.scalar(select(ResearchStep.tool).where(ResearchStep.run_id == run.id, ResearchStep.position == 1)) == f"external:{tool.id}"


@pytest.mark.parametrize("transition", ["approval_after_reservation", "classification_after_reservation", "clearance_before_planning"])
def test_selected_remote_grant_and_result_clearance_are_rechecked_before_paid_io(
    db_session, research_case, seed_users, monkeypatch, transition,
):
    case = _external_case(
        db_session, research_case, seed_users, monkeypatch,
        result_restricted=transition == "clearance_before_planning",
    )
    if transition == "clearance_before_planning":
        from app.core.permissions import SYSTEM_ROLE_IDS
        from app.models.data_policy import DataPolicyRoleGrant, DataPolicyState
        from sqlalchemy import delete
        db_session.execute(delete(DataPolicyRoleGrant).where(
            DataPolicyRoleGrant.label_id == case["restricted"].id,
            DataPolicyRoleGrant.role_id == SYSTEM_ROLE_IDS["analyst"],
        ))
        db_session.get(DataPolicyState, 1).revision += 1
        db_session.commit()
    else:
        original_commit = research_runtime.commit_research_execution
        changed = False

        def commit(db, *, task_run_id):
            nonlocal changed
            original_commit(db, task_run_id=task_run_id)
            reserved = None if changed else db.scalar(select(AIProviderAttemptReceipt.id).where(
                AIProviderAttemptReceipt.task_run_id_snapshot == task_run_id,
                AIProviderAttemptReceipt.state == "reserved",
            ))
            if reserved is not None:
                if transition == "approval_after_reservation":
                    case["tool"].approved = False
                    case["tool"].approval_revision += 1
                else:
                    case["connector"].result_handling_label_id = case["restricted"].id
                    case["connector"].revision += 1
                db.commit()
                changed = True

        monkeypatch.setattr(research_runtime, "commit_research_execution", commit)
    _start(db_session, case)
    calls = _provider(monkeypatch, [])
    with pytest.raises((AIEgressPolicyError, HTTPException, ExportJobAccessDenied)):
        generate_research_run(db_session, task_run_id=case["task_id"])
    assert not calls
    receipts = list(db_session.scalars(select(AIProviderAttemptReceipt).where(AIProviderAttemptReceipt.task_run_id_snapshot == case["task_id"])))
    if transition == "clearance_before_planning":
        assert receipts == []
    else:
        assert len(receipts) == 1 and receipts[0].state == "voided" and receipts[0].io_outcome == "not_sent"


def test_audit_mode_success_records_no_pending_cache_probe_disclosures(db_session, research_case, seed_users, monkeypatch):
    from app.models.data_policy import DataPolicyState
    from app.services.data_access_envelopes import (
        DATA_ACCESS_RESOURCE_AI_TASK_RUN, DataAccessSourceInput, merge_data_access_envelope_sources,
    )
    from tests.integration.test_data_policy_read_coverage import _enable_enforcement

    restricted = _enable_enforcement(db_session, seed_users, monkeypatch)
    state = db_session.get(DataPolicyState, 1)
    state.mode = "audit"
    state.enforced_at = None
    state.enforced_by_user_id = None
    state.revision += 1
    db_session.flush()
    merge_data_access_envelope_sources(
        db_session, resource_type=DATA_ACCESS_RESOURCE_AI_TASK_RUN,
        resource_id=research_case["task_id"], sources=[DataAccessSourceInput(
            source_type="system", source_id=str(research_case["run"].id),
            source_version="synthetic_audit_classification:v1",
            handling_label_id=restricted.id, captured_policy_revision=state.revision,
        )],
    )
    db_session.commit()
    _start(db_session, research_case)
    calls = _provider(monkeypatch, _decisions(research_case))
    generate_research_run(db_session, task_run_id=research_case["task_id"])
    records = list(db_session.scalars(select(AuditLog).where(
        AuditLog.action == "data_policy.egress.would_deny",
        AuditLog.resource_id == str(research_case["task_id"]),
    )))
    assert len(calls) == len(records) == 2
    assert {row.metadata_json["provider_io_state"] for row in records} == {"sent"}
    assert all(row.metadata_json["request_served"] is True for row in records)


def test_token_reservations_fail_closed_before_provider_call(db_session, research_case, monkeypatch):
    payload = payload_for_run(research_case["run"])
    payload["budget"]["max_tokens"] = 1024
    save_payload(research_case["run"], payload)
    db_session.commit()
    _start(db_session, research_case)
    calls = _provider(monkeypatch, [])
    with pytest.raises(ResearchRunStopped) as failure:
        generate_research_run(db_session, task_run_id=research_case["task_id"])
    assert failure.value.code == "research_token_limit"
    assert research_case["run"].tokens_reserved == 0 and not calls


def test_direct_research_provider_call_requires_a_prepared_budgeted_step(db_session, research_case, monkeypatch):
    _start(db_session, research_case)
    calls = _provider(monkeypatch, [])
    with pytest.raises(AIEgressPolicyError):
        ai_integration.request_ai_json_with_usage(
            db_session, research_case["active"], feature_type="research",
            task_run_id=research_case["task_id"], provider_operation_scope="research:1",
            messages=[{"role": "user", "content": "Synthetic unprepared request."}],
            max_completion_tokens=256, max_provider_attempts=1,
        )
    assert not calls
    assert list(db_session.scalars(select(AIProviderAttemptReceipt))) == []


def test_old_delivery_cannot_commit_research_step(db_session, research_case):
    _start(db_session, research_case)
    token = _execution.set(_Execution("old-delivery", {research_case["task_id"]}))
    try:
        with pytest.raises(AIExecutionSuperseded):
            research_checkpoint(db_session, task_run_id=research_case["task_id"])
    finally:
        _execution.reset(token)
    assert research_case["run"].tokens_reserved == 0


def test_broker_offline_queued_cancellation_settles_task_and_native_run(db_session, research_case):
    task = db_session.get(AITaskRun, research_case["task_id"])
    task.metadata_json = {**task.metadata_json, "cancel_requested_at": datetime.now(timezone.utc).isoformat()}
    research_case["run"].cancel_requested = True
    db_session.commit()
    assert reconcile_canceled_ai_tasks(db_session) == 1
    assert task.status == "skipped" and task.reason == "canceled"
    assert research_case["run"].status == "canceled"
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"


def test_real_worker_settles_both_resources_without_provider_io_on_invalid_budget(db_session, research_case, monkeypatch):
    payload = payload_for_run(research_case["run"])
    payload["budget"]["max_tokens"] = 1024
    save_payload(research_case["run"], payload)
    db_session.commit()
    calls = _provider(monkeypatch, [])

    @contextmanager
    def session():
        yield db_session

    monkeypatch.setattr(research_tasks, "SessionLocal", session)
    result = research_tasks.generate_research.apply(args=[str(research_case["task_id"])], task_id="synthetic-delivery").get()
    assert result["status"] == "blocked"
    assert research_case["run"].status == "blocked"
    assert db_session.get(AITaskRun, research_case["task_id"]).status == "error"
    assert not calls


@pytest.mark.parametrize("transition", ["deadline", "canceled"])
def test_known_paid_response_settles_artifact_before_expiry_or_cancel_stops_run(
    db_session, research_case, monkeypatch, transition,
):
    from app.services import research_access
    calls = []

    def completed(active, *, messages, **_kwargs):
        calls.append(messages)
        if transition == "deadline":
            expired = research_case["run"].deadline_at + timedelta(seconds=1)
            monkeypatch.setattr(research_access, "utcnow", lambda: expired)
            monkeypatch.setattr(research_runtime, "utcnow", lambda: expired)
        else:
            task = db_session.get(AITaskRun, research_case["task_id"])
            task.metadata_json = {**task.metadata_json, "cancel_requested_at": datetime.now(timezone.utc).isoformat()}
            research_case["run"].cancel_requested = True
            db_session.flush()
        return AICompletionResult(
            payload={"action": "answer", "answer_markdown": "Synthetic finding from selected metadata [S1]."},
            provider="openai_compatible", model=active.model, latency_ms=3,
            prompt_tokens=300, completion_tokens=100, total_tokens=400,
        )

    @contextmanager
    def session():
        yield db_session

    monkeypatch.setattr(ai_integration, "_call_ai_json", completed)
    monkeypatch.setattr(research_tasks, "SessionLocal", session)
    result = research_tasks.generate_research.apply(args=[str(research_case["task_id"])], task_id="synthetic-delivery").get()
    assert result["status"] == ("blocked" if transition == "deadline" else "canceled")
    receipt = db_session.scalar(select(AIProviderAttemptReceipt).where(AIProviderAttemptReceipt.task_run_id_snapshot == research_case["task_id"]))
    assert receipt.state == "succeeded" and receipt.io_outcome == "response_received"
    step = db_session.scalar(select(ResearchStep).where(ResearchStep.run_id == research_case["run"].id))
    assert decrypt_json(step.payload_encrypted)["completion"] is not None
    assert step.status == result["status"]
    assert len(calls) == 1
    assert payload_for_run(research_case["run"])["answer_markdown"] is None


@pytest.mark.parametrize("entry", ["worker", "sweeper", "old_delivery"])
def test_deleted_owner_orphan_is_terminalized_without_io_or_stale_delivery_mutation(
    db_session, research_case, monkeypatch, entry,
):
    task = db_session.get(AITaskRun, research_case["task_id"])
    if entry == "old_delivery":
        task.celery_task_id = "new-delivery"
        db_session.get(AIWorkflowDispatch, task.id).delivery_id = "new-delivery"
    from app.models.user import User
    owner = db_session.get(User, research_case["run"].owner_user_id)
    run_id = research_case["run"].id
    db_session.delete(owner)
    db_session.commit()
    assert db_session.get(ResearchRun, run_id) is None
    calls = _provider(monkeypatch, [])
    if entry == "sweeper":
        adopt_legacy_workflows(db_session, limit=50)
        db_session.commit()
    else:
        @contextmanager
        def session():
            yield db_session
        monkeypatch.setattr(research_tasks, "SessionLocal", session)
        result = research_tasks.generate_research.apply(
            args=[str(task.id)], task_id="old-delivery" if entry == "old_delivery" else "synthetic-delivery",
        ).get()
        assert result["status"] == ("skipped" if entry == "old_delivery" else "error")
    db_session.refresh(task)
    if entry == "old_delivery":
        assert task.status == "queued" and task.celery_task_id == "new-delivery"
    else:
        assert task.status == "error" and task.reason == "research_resource_unavailable"
        assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"
    assert not calls


@pytest.mark.parametrize("transition", ["token", "delegation"])
def test_bound_report_grant_revocation_after_reservation_voids_before_provider_io(
    db_session, command_context, monkeypatch, transition,
):
    client = None
    if transition == "delegation":
        settings = get_settings()
        monkeypatch.setattr(settings, "mcp_enabled", True)
        monkeypatch.setattr(settings, "mcp_oauth_enabled", True)
        monkeypatch.setattr(settings, "public_app_url", "https://threatlens.test")
        token, authority, client = _token_authority(
            db_session, command_context["principal"], delegated=True,
            cap={"enforced": False, "allowed_label_ids": []},
        )
        command_context = {**command_context, "authority": authority, "token": token}
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    ai_ops.start_ai_task_run(db_session, run_id=accepted.task_run.id, celery_task_id="bound-report")
    db_session.commit()
    active = replace(ai_config.load_active_ai_settings(db_session), ai_enabled=True, ai_configured=True, base_url="https://synthetic-provider.test/v1", model="synthetic-model", request_max_retries=0)
    calls = _provider(monkeypatch, [])
    revoked = False

    def commit():
        nonlocal revoked
        db_session.commit()
        reserved = None if revoked else db_session.scalar(select(AIProviderAttemptReceipt.id).where(
            AIProviderAttemptReceipt.task_run_id_snapshot == accepted.task_run.id,
            AIProviderAttemptReceipt.state == "reserved",
        ))
        if reserved is not None:
            target = client if transition == "delegation" else command_context["token"]
            target.revoked_at = datetime.now(timezone.utc)
            db_session.commit()
            revoked = True

    with pytest.raises(AIEgressPolicyError):
        ai_integration.request_ai_json_with_usage(
            db_session, active, feature_type="report", report_id=accepted.report.id,
            task_run_id=accepted.task_run.id, provider_operation_scope="report:authority_test",
            messages=[{"role": "user", "content": "Synthetic owned report request."}],
            max_completion_tokens=256, max_provider_attempts=1, execution_commit=commit,
        )
    assert not calls
    receipt = db_session.scalar(select(AIProviderAttemptReceipt).where(AIProviderAttemptReceipt.task_run_id_snapshot == accepted.task_run.id))
    assert receipt is not None and receipt.state == "voided" and receipt.io_outcome == "not_sent"
