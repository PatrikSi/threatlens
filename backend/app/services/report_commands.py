"""Shared accepted-report commands for HTTP, MCP and native research callers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ai_task_run import AITaskRun
from app.models.report import Report
from app.models.user import User
from app.schemas.reports import ReportCreateRequest
from app.services.ai_config import load_active_ai_settings
from app.services.ai_context_budget import AIContextBudgetError
from app.services.ai_telemetry_data_policy import ai_task_run_access_predicate
from app.services.audit import record_audit
from app.services.authorization import (
    AuthorizationContext,
    AuthorizationStateUnavailable,
    fence_authorization_context,
)
from app.services.data_access_policy import (
    DataAccessContext,
    DataPolicyError,
    fence_data_access_context,
)
from app.services.export_job_access import ExportJobAccessDenied
from app.services.export_query import (
    ExportAuthorizationChangedError,
    ExportSnapshotChangedError,
)
from app.services.report_availability import (
    ReportingUnavailableError,
    ensure_reporting_available,
)
from app.services.report_command_authority import (
    ReportCommandAuthority,
    attach_report_command_authority,
    authorize_report_command_authority,
)
from app.services.report_idempotency import (
    ReportIdempotencyConflictError,
    ReportIdempotencyError,
    ReportRequestIdentity,
    build_report_create_identity,
    build_report_operation_identity,
    find_report_create_replay,
)
from app.services.report_read_access import get_accessible_report
from app.services.report_sources import (
    build_report_source_plan,
    filters_for_report_period,
)
from app.services.report_storage import ReportStorageError, create_report_from_plan
from app.services.report_templates import get_visible_report_template
from app.tasks.report_tasks import create_report_task_run


@dataclass(frozen=True)
class QueuedReportCommand:
    report: Report
    task_run: AITaskRun
    created: bool


def queue_report_command(
    db: Session,
    *,
    principal: User,
    authorization: AuthorizationContext,
    data_access: DataAccessContext,
    payload: ReportCreateRequest,
    idempotency_key: str | None = None,
    initiating_authority: ReportCommandAuthority | None = None,
    force_review: bool = False,
    no_delivery: bool = False,
    trigger_source: Literal["manual", "scheduled", "retry"] = "manual",
    selected_item_ids: list[uuid.UUID] | None = None,
    before_commit: Callable[[Report, AITaskRun], None] | None = None,
) -> QueuedReportCommand:
    """Commit report, frozen evidence, task, idempotency and audit atomically.

    Queue publication remains caller-owned, after this function returns. Durable
    report dispatch recovers an accepted command when publication is unavailable.
    """
    if (
        not isinstance(principal, User)
        or authorization.principal_type != "user"
        or data_access.principal_type != "user"
        or principal.id != authorization.principal_id
        or principal.id != data_access.principal_id
        or not authorization.has("write:reports")
    ):
        raise HTTPException(403, "Report generation requires write access to reports.")
    if (force_review or no_delivery) and initiating_authority is None:
        raise HTTPException(403, "Draft commands require an initiating credential.")
    if trigger_source not in {"manual", "scheduled", "retry"}:
        raise HTTPException(422, "Unsupported report trigger source.")
    if initiating_authority is not None:
        if idempotency_key is None:
            raise HTTPException(
                400, "Credential-bound draft commands require an Idempotency-Key."
            )
        if initiating_authority.principal_id != principal.id:
            raise HTTPException(403, "The initiating command owner does not match.")
        try:
            authorization, data_access = authorize_report_command_authority(
                db,
                authority=initiating_authority,
                required_permissions=("write:reports",),
            )
        except ExportJobAccessDenied as exc:
            raise HTTPException(
                403, "The initiating command authority is unavailable."
            ) from exc

    filters = filters_for_report_period(
        payload.filters,
        period_start=payload.period_start,
        period_end=payload.period_end,
    )
    updates = {"filters": filters}
    if no_delivery:
        updates["deliver_when_ready"] = False
    payload = payload.model_copy(update=updates)
    identity = _request_identity(
        idempotency_key,
        payload=payload,
        authority=initiating_authority,
        force_review=force_review,
        no_delivery=no_delivery,
        trigger_source=trigger_source,
        selected_item_ids=selected_item_ids,
    )
    _refence_context(db, authorization=authorization, data_access=data_access)
    replay = _find_replay(db, principal.id, identity, data_access)
    if replay is not None:
        return QueuedReportCommand(*replay, created=False)

    active = _active_reporting_settings(db)
    template = None
    if payload.template_id:
        template = get_visible_report_template(
            db,
            template_id=payload.template_id,
            user_id=principal.id,
        )
        if template is None:
            raise HTTPException(404, "Report template not found")
    try:
        plan = build_report_source_plan(
            db,
            user_id=principal.id,
            filters=filters,
            excluded_item_ids=payload.excluded_item_ids,
            prompt=payload.prompt,
            sections=payload.sections,
            active=active,
            data_access=data_access,
            **(
                {"selected_item_ids": selected_item_ids}
                if selected_item_ids is not None
                else {}
            ),
        )
        report = create_report_from_plan(
            db,
            user_id=principal.id,
            payload=payload,
            plan=plan,
            template=template,
            active=active,
            trigger_source=trigger_source,
            request_idempotency_key=identity.legacy_key if identity else None,
            request_idempotency_key_hash=identity.key_hash if identity else None,
            request_fingerprint=identity.fingerprint if identity else None,
            review_required=True,
        )
        run = create_report_task_run(
            db,
            report=report,
            actor_user_id=principal.id,
            trigger_source=trigger_source,
            originating_request=True,
        )
        if initiating_authority is not None:
            attach_report_command_authority(
                db,
                run=run,
                report=report,
                authority=initiating_authority,
                force_review=force_review,
                no_delivery=no_delivery,
            )
        record_audit(
            db,
            actor_user_id=principal.id,
            action="reports.generate.queue",
            resource_type="report",
            resource_id=str(report.id),
            metadata={
                "source_count": report.included_source_count,
                "estimated_input_tokens": report.estimated_input_tokens,
                "estimated_batches": report.generation_batches,
            },
        )
        if before_commit is not None:
            before_commit(report, run)
        db.commit()
        _refence_context(db, authorization=authorization, data_access=data_access)
        if initiating_authority is not None:
            # Acceptance may have committed just before credential expiry or
            # revocation. Keep that accepted work durable while denying its reply.
            authorize_report_command_authority(
                db,
                authority=initiating_authority,
                required_permissions=("write:reports",),
            )
        committed = (
            _find_replay(db, principal.id, identity, data_access)
            if identity is not None
            else _accessible_report_task(
                db,
                report_id=report.id,
                run_id=run.id,
                data_access=data_access,
            )
        )
        if committed is None:
            raise HTTPException(
                409,
                "The committed report request is no longer available. Reload reports before retrying.",
            )
        return QueuedReportCommand(*committed, created=True)
    except ExportSnapshotChangedError as exc:
        raise HTTPException(
            409,
            "Matching articles changed while the report was being prepared. Try generating it again.",
        ) from exc
    except ExportAuthorizationChangedError as exc:
        raise HTTPException(
            409,
            "Your data access changed while the report was being prepared. Try generating it again.",
        ) from exc
    except (AIContextBudgetError, ReportStorageError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except ExportJobAccessDenied as exc:
        raise HTTPException(
            403, "The initiating command authority is unavailable."
        ) from exc
    except IntegrityError:
        db.rollback()
        _refence_context(db, authorization=authorization, data_access=data_access)
        if initiating_authority is not None:
            authorize_report_command_authority(
                db,
                authority=initiating_authority,
                required_permissions=("write:reports",),
            )
        replay = _find_replay(db, principal.id, identity, data_access)
        if replay is not None:
            return QueuedReportCommand(*replay, created=False)
        raise


def _request_identity(
    key,
    *,
    payload,
    authority,
    force_review,
    no_delivery,
    trigger_source,
    selected_item_ids=None,
) -> ReportRequestIdentity | None:
    try:
        if (
            authority is None
            and not force_review
            and not no_delivery
            and trigger_source == "manual"
            and selected_item_ids is None
        ):
            return build_report_create_identity(key, payload=payload)
        boundary = authority.model_dump(mode="json") if authority is not None else None
        if boundary is not None:
            # Canonicalize set-valued ceilings across processes and restarts.
            boundary["required_permissions"] = sorted(boundary["required_permissions"])
            boundary["credential"]["permissions"] = sorted(
                boundary["credential"]["permissions"]
            )
            boundary["credential"]["allowed_label_ids"] = sorted(
                boundary["credential"]["allowed_label_ids"]
            )
            if boundary["delegation"] is not None:
                cap = boundary["delegation"]["label_cap"]
                cap["allowed_label_ids"] = sorted(cap["allowed_label_ids"])
        return build_report_operation_identity(
            key,
            operation="report:create",
            payload={
                "version": 1,
                "payload": payload.model_dump(mode="json"),
                "authority": boundary,
                "force_review": force_review,
                "no_delivery": no_delivery,
                "trigger_source": trigger_source,
                **(
                    {
                        "selected_item_ids": sorted(
                            str(value) for value in set(selected_item_ids)
                        )
                    }
                    if selected_item_ids is not None
                    else {}
                ),
            },
        )
    except ReportIdempotencyError as exc:
        raise HTTPException(400, str(exc)) from exc


def _find_replay(db, user_id, identity, data_access):
    try:
        return find_report_create_replay(
            db,
            user_id=user_id,
            identity=identity,
            data_access=data_access,
        )
    except ReportIdempotencyError as exc:
        raise HTTPException(
            409 if isinstance(exc, ReportIdempotencyConflictError) else 400,
            str(exc),
        ) from exc


def _refence_context(db, *, authorization, data_access):
    try:
        fence_authorization_context(db, authorization)
        fence_data_access_context(db, data_access)
    except (AuthorizationStateUnavailable, DataPolicyError) as exc:
        raise HTTPException(
            409,
            "Report authorization changed while the request was in progress. Retry the request.",
        ) from exc


def _active_reporting_settings(db):
    active = load_active_ai_settings(db, feature_type="report")
    try:
        ensure_reporting_available(active)
    except ReportingUnavailableError as exc:
        raise HTTPException(409, str(exc)) from exc
    return active


def _accessible_report_task(
    db,
    *,
    report_id: uuid.UUID,
    run_id: uuid.UUID,
    data_access: DataAccessContext,
):
    report = get_accessible_report(db, report_id=report_id, data_access=data_access)
    run = db.scalar(
        select(AITaskRun).where(
            AITaskRun.id == run_id,
            AITaskRun.report_id == report_id,
            ai_task_run_access_predicate(data_access),
        )
    )
    return (report, run) if report is not None and run is not None else None
