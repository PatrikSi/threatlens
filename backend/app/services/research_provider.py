"""Research provider authority and atomic, replayable planner completions."""

from __future__ import annotations

import re
import uuid

from starlette.exceptions import HTTPException
from sqlalchemy import select

from app.core.config import get_settings
from app.models.ai_task_run import AITaskRun
from app.models.research import ResearchRun, ResearchStep
from app.schemas.research import ResearchBudget, ResearchPlan
from app.services.ai_egress_data_policy import AIEgressAuthorization, AIEgressPolicyError, _enforce_envelope, mark_ai_egress_provider_io_state
from app.services.ai_execution_ownership import require_ai_execution
from app.services.ai_output_storage import validate_output_storage
from app.services.ai_provider_client import AICompletionResult
from app.services.ai_provider_selection import lock_selected_provider
from app.services.data_access_envelopes import DATA_ACCESS_RESOURCE_AI_TASK_RUN
from app.services.data_access_policy import DataPolicyError
from app.services.export_job_access import ExportJobAccessDenied
from app.services.research_access import current_run_context, decrypt_research_state, payload_for_run
from app.services.research_connectors import ResearchConnectorError, capture_research_tool_grants
from app.services.research_tools import INTERNAL_TOOLS, ResearchToolError, assert_current_source_revisions
from app.services.secret_storage import encrypt_json

COMPLETION_FIELDS = (
    "payload", "provider", "model", "latency_ms", "prompt_tokens",
    "completion_tokens", "total_tokens", "attempt_count", "prompt_char_count", "response_char_count",
)
_SCOPE = re.compile(r"research:([1-9][0-9]*)\Z")


def research_step_payload(step: ResearchStep) -> dict:
    """Require authenticated encrypted state before interpreting a checkpoint."""
    try:
        saved = decrypt_research_state(step.payload_encrypted)
        if not isinstance(saved, dict):
            raise ValueError("Invalid research step state")
        return saved
    except (HTTPException, ValueError, TypeError) as exc:
        raise _blocked("Saved research checkpoint is unavailable; automatic replay was blocked.") from exc


def bound_research_run(db, *, task_run_id: uuid.UUID) -> tuple[AITaskRun, ResearchRun]:
    task = db.get(AITaskRun, task_run_id)
    try:
        identifier = uuid.UUID((task.metadata_json or {})["research_run_id"]) if task else None
    except (ValueError, KeyError, TypeError) as exc:
        raise _blocked("Research task binding is unavailable.") from exc
    run = db.get(ResearchRun, identifier) if identifier else None
    if (
        task is None or run is None or task.task_type != "research"
        or run.ai_task_run_id != task.id or task.actor_user_id != run.owner_user_id
        or task.item_id is not None or task.report_id is not None or task.daily_brief_id is not None
    ):
        raise _blocked("Research task binding is unavailable.")
    return task, run


def authorize_research_provider_io(
    db, *, task_run_id, feature_type, item_id, daily_brief_id, report_id,
    request_fingerprint="",
) -> AIEgressAuthorization:
    try:
        return _authorize_research_provider_io(
            db, task_run_id=task_run_id, feature_type=feature_type, item_id=item_id,
            daily_brief_id=daily_brief_id, report_id=report_id,
            request_fingerprint=request_fingerprint,
        )
    except (HTTPException, ExportJobAccessDenied, DataPolicyError, ResearchToolError, ResearchConnectorError, ValueError) as exc:
        raise _blocked("Research credential, evidence access or execution policy changed.") from exc


def _authorize_research_provider_io(
    db, *, task_run_id, feature_type, item_id, daily_brief_id, report_id,
    request_fingerprint="",
) -> AIEgressAuthorization:
    if task_run_id is None or feature_type != "research" or any(value is not None for value in (item_id, daily_brief_id, report_id)):
        raise _blocked("Research provider lineage is unavailable.")
    if not get_settings().research_enabled:
        raise _blocked("Native research is disabled.")
    task, run = bound_research_run(db, task_run_id=task_run_id)
    context = current_run_context(db, run, executing=True)
    task = db.scalar(select(AITaskRun).where(AITaskRun.id == task.id).with_for_update().execution_options(populate_existing=True))
    require_ai_execution(task)
    if task.status != "running" or task.finished_at is not None or (task.metadata_json or {}).get("cancel_requested_at"):
        raise _blocked("Research was canceled or already settled.")
    if not task.data_access_lineage_complete:
        raise _blocked("Research provider lineage is incomplete.")
    payload = payload_for_run(run)
    budget = ResearchBudget.model_validate(payload["budget"])
    step = db.scalar(select(ResearchStep).where(
        ResearchStep.run_id == run.id, ResearchStep.request_digest == request_fingerprint,
    ).with_for_update().execution_options(populate_existing=True))
    if step is None or not 1 <= step.position <= budget.max_steps:
        raise _blocked("Research provider I/O requires an accepted planner step.")
    saved = research_step_payload(step)
    reservation = saved.get("token_reservation")
    if (
        type(reservation) is not int or reservation < 1
        or not reservation <= run.tokens_reserved <= budget.max_tokens
        or not 0 <= run.tool_calls <= budget.max_steps
        or (step.status != "reserved" and saved.get("completion") is None)
    ):
        raise _blocked("Research provider reservation is unavailable or exceeds its accepted budget.")
    assert_current_source_revisions(db, payload)
    grants = capture_research_tool_grants(
        db, tool_ids=[uuid.UUID(value) for value in payload.get("external_tool_ids", [])],
        data_access=context.data_access,
        source_ids=[uuid.UUID(source["item_id"]) for source in payload["sources"]],
        report_ids=[uuid.UUID(reference["id"]) for reference in payload.get("report_references", [])],
    )
    if grants != payload.get("tool_grants", {}):
        raise _blocked("Selected research connector authority changed.")
    audit = _enforce_envelope(
        db, resource_type=DATA_ACCESS_RESOURCE_AI_TASK_RUN,
        resource_id=task.id, context=context.data_access,
        iam_revision=context.authorization.policy_revision,
        request_fingerprint=request_fingerprint,
    )
    return AIEgressAuthorization(
        request_fingerprint=request_fingerprint, audit_log_id=audit.id if audit else None,
        iam_revision=context.authorization.policy_revision,
        data_policy_revision=context.data_access.policy_revision,
        data_policy_mode=context.data_access.mode,
    )


def _step(db, *, task_run_id, operation_scope):
    task, run = bound_research_run(db, task_run_id=task_run_id)
    match = _SCOPE.fullmatch(operation_scope)
    if not match or not 1 <= int(match[1]) <= 12:
        raise _blocked("Research planner operation is invalid.")
    step = db.scalar(select(ResearchStep).where(
        ResearchStep.run_id == run.id, ResearchStep.position == int(match[1]),
    ).with_for_update().execution_options(populate_existing=True))
    return task, run, step


def load_research_stage_completion(
    db, *, task_run_id, operation_scope, request_fingerprint,
) -> AICompletionResult | None:
    _, _, step = _step(db, task_run_id=task_run_id, operation_scope=operation_scope)
    if step is None:
        return None
    if step.request_digest != request_fingerprint:
        raise _blocked("Research planner inputs changed after this step was accepted.")
    saved = research_step_payload(step)
    completion = saved.get("completion")
    if completion is None:
        return None
    try:
        if not isinstance(completion, dict) or set(completion) != set(COMPLETION_FIELDS):
            raise ValueError("Invalid completion fields")
        validate_output_storage(completion["payload"], max_bytes=get_settings().ai_response_max_bytes)
        ResearchPlan.model_validate(completion["payload"])
        for field in COMPLETION_FIELDS[3:]:
            value = completion[field]
            if value is None and field in {"prompt_tokens", "completion_tokens", "total_tokens"}:
                continue
            if type(value) is not int or not 0 <= value <= 2_147_483_647:
                raise ValueError("Invalid completion usage")
        return AICompletionResult(**completion)
    except (ValueError, TypeError, KeyError) as exc:
        raise _blocked("Saved research completion is unavailable; automatic provider replay was blocked.") from exc


def replay_research_stage(db, *, active, task_run_id, operation_scope, fingerprint,
                          checkpoint, commit_progress, enforce):
    """Reauthorize a saved planner result through the request runtime's commit."""
    if task_run_id is None:
        return None
    if checkpoint is not None:
        checkpoint()
    authorization = enforce(
        db, feature_type="research", item_id=None, daily_brief_id=None,
        report_id=None, request_fingerprint=fingerprint,
    )
    cached = load_research_stage_completion(
        db, task_run_id=task_run_id, operation_scope=operation_scope,
        request_fingerprint=fingerprint,
    )
    if cached is None:
        mark_ai_egress_provider_io_state(db, authorization=authorization, state="not_sent", attempt_count=0)
        return None
    lock_selected_provider(db, active)
    mark_ai_egress_provider_io_state(db, authorization=authorization, state="not_sent", attempt_count=0)
    commit_progress()
    return cached


def store_research_stage_completion(
    db, *, task_run_id, operation_scope, request_fingerprint, completion,
) -> None:
    task, run, step = _step(db, task_run_id=task_run_id, operation_scope=operation_scope)
    require_ai_execution(task)
    if step is None or step.request_digest != request_fingerprint:
        raise _blocked("Research planner artifact does not match the accepted step.")
    values = {field: getattr(completion, field) for field in COMPLETION_FIELDS}
    saved = research_step_payload(step)
    if saved.get("completion") is not None:
        if saved["completion"] != values:
            raise _blocked("A different research completion is already stored.")
        return
    plan = ResearchPlan.model_validate(completion.payload)
    saved.update(completion=values, plan=plan.model_dump(mode="json"))
    validate_output_storage(saved, max_bytes=1_048_576)
    # Model proposals remain encrypted; plaintext metadata names only trusted
    # server tools or exact external tool identifiers accepted for this run.
    if plan.action == "answer":
        step.tool = "answer"
    elif plan.tool in INTERNAL_TOOLS or plan.tool in {
        f"external:{identifier}"
        for identifier in payload_for_run(run).get("external_tool_ids", [])
    }:
        step.tool = plan.tool
    else:
        step.tool = "rejected_tool"
    step.status = "planned"
    step.payload_encrypted = encrypt_json(saved)
    db.add(step)


def research_checkpointed_fingerprints(db, run: ResearchRun) -> set[str]:
    fingerprints = set()
    for step in db.scalars(select(ResearchStep).where(ResearchStep.run_id == run.id)):
        saved = research_step_payload(step)
        if saved.get("completion") is not None:
            load_research_stage_completion(
                db, task_run_id=run.ai_task_run_id,
                operation_scope=f"research:{step.position}", request_fingerprint=step.request_digest,
            )
            fingerprints.add(step.request_digest)
    return fingerprints


def settle_research_steps(db, *, run_id, status, code, message):
    for step in db.scalars(select(ResearchStep).where(
        ResearchStep.run_id == run_id, ResearchStep.status != "complete",
    ).with_for_update()):
        step.status, step.error_code = status, code
        try:
            saved = research_step_payload(step)
            saved["output_summary"] = message
            step.payload_encrypted = encrypt_json(saved)
        except (ValueError, TypeError):
            # Terminal bookkeeping must survive an unreadable saved artifact
            # without promoting legacy plaintext into trusted encrypted state.
            pass
        db.add(step)


def _blocked(message):
    return AIEgressPolicyError(message, retryable=False)
