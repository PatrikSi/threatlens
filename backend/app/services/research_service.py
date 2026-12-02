"""Durable research acceptance and owner-scoped projections, without model I/O."""

from __future__ import annotations

import uuid
import hashlib
from datetime import timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article
from app.models.feed import Feed
from app.models.item import Item
from app.models.research import ResearchRun, ResearchSession, ResearchStep
from app.schemas.research import (
    ResearchRunCreate,
    ResearchRunView,
    ResearchSessionCreate,
    ResearchSessionView,
)
from app.services.data_access_policy import handling_label_access_predicate
from app.services.audit import record_audit
from app.services.export_job_access import export_source_snapshot
from app.services.research_access import (
    TERMINAL_RESEARCH,
    assert_evidence_access,
    authorized_baseline_report,
    digest,
    decrypt_research_state,
    fail,
    owner_run,
    owner_session,
    payload_for_run,
    request_identity,
    utcnow,
)
from app.services.secret_storage import encrypt_json


def require_enabled():
    if not get_settings().research_enabled:
        fail("research_disabled", "Research is disabled for this installation.", 403)


def _lock_intake(db, user_id):
    # One short acceptance transaction per owner; do not hold this during model I/O.
    if not db.scalar(
        select(func.pg_try_advisory_xact_lock(706, user_id.int % 2_147_483_647))
    ):
        fail(
            "research_intake_busy",
            "Another research request is being accepted. Retry with the same request key.",
        )


def create_session(
    db: Session, *, user, payload: ResearchSessionCreate, idempotency_key: str | None
):
    require_enabled()
    _lock_intake(db, user.id)
    key = request_identity(idempotency_key, operation="research_session")
    request_digest = digest(payload.model_dump(mode="json"))
    existing = db.scalar(
        select(ResearchSession).where(
            ResearchSession.owner_user_id == user.id,
            ResearchSession.request_key_hash == key,
        )
    )
    if existing:
        if existing.request_digest != request_digest:
            fail(
                "idempotency_conflict",
                "This request key belongs to a different research session.",
            )
        return existing
    count = db.scalar(
        select(func.count())
        .select_from(ResearchSession)
        .where(ResearchSession.owner_user_id == user.id)
    )
    if count >= 200:
        fail(
            "research_session_limit",
            "Delete older research sessions before creating another.",
        )
    session = ResearchSession(
        owner_user_id=user.id,
        title=payload.title.strip(),
        revision=1,
        request_key_hash=key,
        request_digest=request_digest,
    )
    db.add(session)
    db.flush()
    record_audit(
        db,
        actor_user_id=user.id,
        action="research.session.create",
        resource_type="research_session",
        resource_id=str(session.id),
    )
    return session


def _candidate_sources(db, payload, access):
    scope = payload.scope
    statement = (
        select(
            Item.id,
            func.substr(Item.title, 1, 512).label("title"),
            case((func.length(Item.url) <= 2048, Item.url), else_=None).label("url"),
            func.substr(Item.summary, 1, 1500).label("summary"),
            Item.published_at,
            Item.classification_required_version,
            Article.id.label("article_id"),
            Article.retrieved_at,
        )
        .join(Feed, Item.feed_id == Feed.id)
        .outerjoin(Article, Article.item_id == Item.id)
        .where(
            handling_label_access_predicate(Feed.handling_label_id, access),
        )
    )
    if scope.q:
        query = scope.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        statement = statement.where(
            or_(
                Item.title.ilike(f"%{query}%", escape="\\"),
                Item.summary.ilike(f"%{query}%", escape="\\"),
            )
        )
    if scope.feed_ids:
        statement = statement.where(Item.feed_id.in_(scope.feed_ids))
    if scope.item_ids:
        statement = statement.where(Item.id.in_(scope.item_ids))
    if scope.since:
        statement = statement.where(Item.first_seen_at >= scope.since)
    if scope.until:
        statement = statement.where(Item.first_seen_at < scope.until)
    rows = db.execute(
        statement.order_by(Item.first_seen_at.desc(), Item.id.desc()).limit(
            payload.budget.max_sources + 1
        )
    ).all()
    if scope.item_ids and {row.id for row in rows} != set(scope.item_ids):
        fail(
            "research_selection_unavailable",
            "Some selected articles are unavailable or outside the selected scope.",
            403,
        )
    omitted = len(rows) > payload.budget.max_sources
    if omitted:
        rows = rows[: payload.budget.max_sources]
    return [
        dict(
            item_id=str(row.id),
            title=row.title,
            url=row.url,
            summary=row.summary,
            source_revision=hashlib.sha256(
                f"{row.article_id}:{row.retrieved_at}:{row.classification_required_version}".encode()
            ).hexdigest(),
            published_at=row.published_at.isoformat() if row.published_at else None,
        )
        for row in rows
    ], omitted


def accept_run(
    db: Session,
    *,
    user,
    session_id: uuid.UUID,
    payload: ResearchRunCreate,
    authority,
    data_access,
    idempotency_key: str | None,
):
    require_enabled()
    from app.services.report_command_authority import authorize_report_command_authority

    authorization, data_access = authorize_report_command_authority(
        db, authority=authority
    )
    _lock_intake(db, user.id)
    session = owner_session(db, session_id, user.id, lock=True)
    key = request_identity(idempotency_key, operation="research_run")
    intent_digest = digest([str(session_id), payload.model_dump(mode="json")])
    existing = db.scalar(
        select(ResearchRun).where(
            ResearchRun.owner_user_id == user.id, ResearchRun.request_key_hash == key
        )
    )
    if existing:
        if existing.request_digest != intent_digest:
            fail(
                "idempotency_conflict",
                "This request key belongs to a different research operation.",
            )
        assert_evidence_access(db, existing, data_access, authorization=authorization)
        return existing
    if session.revision != payload.expected_revision:
        fail(
            "research_revision_conflict",
            "Research changed. Refresh its saved state before submitting a new run.",
        )
    active = db.scalar(
        select(func.count())
        .select_from(ResearchRun)
        .where(
            ResearchRun.owner_user_id == user.id,
            ResearchRun.status.in_(["queued", "running"]),
        )
    )
    session_active = db.scalar(
        select(ResearchRun.id)
        .where(
            ResearchRun.session_id == session.id,
            ResearchRun.status.in_(["queued", "running"]),
        )
        .limit(1)
    )
    if active >= 2 or session_active:
        fail(
            "research_active_limit",
            "Wait for or cancel active research before starting another run.",
        )
    count = db.scalar(
        select(func.count())
        .select_from(ResearchRun)
        .where(ResearchRun.session_id == session.id)
    )
    if count >= 100:
        fail(
            "research_run_limit",
            "This session reached its history limit. Create another session.",
        )
    from app.services.ai_config import load_active_ai_settings

    active_settings = load_active_ai_settings(db, feature_type="research")
    if not active_settings.ai_enabled or not active_settings.ai_configured:
        fail(
            "research_ai_unavailable",
            "Configure an enabled AI provider before starting research.",
            503,
        )
    sources, omitted = _candidate_sources(db, payload, data_access)
    references = []
    if payload.baseline_report_id:
        if not authority.credential.permissions or not user:
            fail("research_report_unavailable", "Report access is required.", 403)
        from app.services.report_command_authority import (
            authorize_report_command_authority,
        )

        authorize_report_command_authority(
            db, authority=authority, required_permissions=("read:reports",)
        )
        report = authorized_baseline_report(
            db, report_id=payload.baseline_report_id, access=data_access
        )
        references.append(
            {"id": str(report.id), "editorial_version": report.editorial_version}
        )
    from app.services.research_connectors import capture_research_tool_grants

    grants = capture_research_tool_grants(
        db,
        tool_ids=payload.external_tool_ids,
        data_access=data_access,
        source_ids=[uuid.UUID(s["item_id"]) for s in sources],
        report_ids=[payload.baseline_report_id] if payload.baseline_report_id else [],
    )
    run_id = uuid.uuid4()
    from app.services.ai_ops import queue_ai_task_run

    task = queue_ai_task_run(
        db,
        task_type="research",
        trigger_source="manual",
        actor_user_id=user.id,
        metadata={"research_run_id": str(run_id)},
        target_count=payload.budget.max_steps,
    )
    accepted = payload.model_dump(mode="json", exclude={"expected_revision"})
    accepted.update(
        sources=sources,
        report_references=references,
        evidence=[],
        answer_markdown=None,
        warnings=(
            [
                "Selection was limited to the newest matching articles by the accepted source budget."
            ]
            if omitted
            else []
        )
        + (
            [
                "No local articles match this selection. Findings must cite the explicitly selected baseline or approved external tool evidence."
            ]
            if not sources
            else []
        ),
        tool_grants=grants,
    )
    run = ResearchRun(
        id=run_id,
        session_id=session.id,
        owner_user_id=user.id,
        ai_task_run_id=task.id,
        status="queued",
        revision=1,
        request_key_hash=key,
        request_digest=intent_digest,
        authorization_encrypted=encrypt_json(authority.model_dump(mode="json")),
        payload_encrypted=encrypt_json(accepted),
        source_encrypted=encrypt_json(
            export_source_snapshot(db, [uuid.UUID(s["item_id"]) for s in sources])
        ),
        deadline_at=utcnow() + timedelta(seconds=payload.budget.max_elapsed_seconds),
        tokens_reserved=0,
        tool_calls=0,
        cancel_requested=False,
    )
    db.add(run)
    from app.services.research_access import save_payload

    save_payload(run, accepted)
    db.flush()
    from app.services.ai_telemetry_data_policy import capture_ai_task_run_data_access

    if grants:
        from app.services.data_access_envelopes import (
            DataAccessSourceInput, DATA_ACCESS_RESOURCE_AI_TASK_RUN, merge_data_access_envelope_sources,
        )
        merge_data_access_envelope_sources(db, resource_type=DATA_ACCESS_RESOURCE_AI_TASK_RUN, resource_id=task.id,
            sources=[DataAccessSourceInput(source_type="research_mcp_result", source_id=grant["connector_id"],
                source_version=f"v1:{identifier}:{grant['schema_digest']}:{grant['connector_revision']}:{grant['approval_revision']}",
                source_digest=grant["schema_digest"], handling_label_id=uuid.UUID(grant["result_handling_label_id"]),
                captured_policy_revision=data_access.policy_revision, captured_at=run.created_at)
                for identifier, grant in grants.items()])

    if not sources and not payload.baseline_report_id and payload.external_tool_ids:
        from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
        from app.services.data_access_envelopes import (
            DataAccessSourceInput,
            DATA_ACCESS_RESOURCE_AI_TASK_RUN,
            merge_data_access_envelope_sources,
        )

        merge_data_access_envelope_sources(
            db,
            resource_type=DATA_ACCESS_RESOURCE_AI_TASK_RUN,
            resource_id=task.id,
            sources=[
                DataAccessSourceInput(
                    source_type="system",
                    source_id=str(run.id),
                    source_version="research_user_question:v1",
                    handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID,
                    captured_policy_revision=data_access.policy_revision,
                    captured_at=run.created_at,
                )
            ],
        )
    capture_ai_task_run_data_access(
        db,
        run_id=task.id,
        item_ids=[uuid.UUID(s["item_id"]) for s in sources],
        report_id=payload.baseline_report_id,
        complete=True,
    )
    record_audit(
        db,
        actor_user_id=user.id,
        action="research.run.queue",
        resource_type="ai_task_run",
        resource_id=str(task.id),
        metadata={"research_run_id": str(run.id), "source_count": len(sources)},
    )
    session.revision += 1
    session.updated_at = utcnow()
    db.add(session)
    return run


def run_view(
    db: Session, run: ResearchRun, *, access, authorization
) -> ResearchRunView:
    assert_evidence_access(db, run, access, authorization=authorization)
    payload = payload_for_run(run)
    steps = list(
        db.scalars(
            select(ResearchStep)
            .where(ResearchStep.run_id == run.id)
            .order_by(ResearchStep.position)
        )
    )
    now = utcnow()
    started = run.created_at
    from app.models.ai_task_run import AITaskRun
    finished = db.scalar(select(AITaskRun.finished_at).where(AITaskRun.id == run.ai_task_run_id)) if run.status in TERMINAL_RESEARCH else None
    elapsed = max(
        0,
        int(
            (
                ((finished or run.updated_at) if run.status in TERMINAL_RESEARCH else now) - started
            ).total_seconds()
            * 1000
        ),
    )
    return ResearchRunView(
        id=run.id,
        session_id=run.session_id,
        revision=run.revision,
        status=run.status,
        question=payload["question"],
        answer_markdown=payload.get("answer_markdown"),
        scope=payload["scope"],
        budget=payload["budget"],
        external_tool_ids=payload["external_tool_ids"],
        baseline_report_id=payload.get("baseline_report_id"),
        evidence=payload.get("evidence", []),
        accepted_article_count=len(payload.get("sources", [])),
        warnings=payload.get("warnings", []),
        steps=[
            dict(
                id=s.id,
                position=s.position,
                tool=s.tool,
                status=s.status,
                input_summary=(decrypt_research_state(s.payload_encrypted) or {}).get(
                    "input_summary"
                ),
                output_summary=(decrypt_research_state(s.payload_encrypted) or {}).get(
                    "output_summary"
                ),
                error_code=s.error_code,
                elapsed_ms=s.elapsed_ms,
            )
            for s in steps
        ],
        usage=dict(
            tool_calls=run.tool_calls,
            tokens_reserved=run.tokens_reserved,
            elapsed_ms=elapsed,
        ),
        cancel_requested=run.cancel_requested,
        error_code=run.error_code,
        error_message=payload.get("error_message"),
        report_id=run.report_id,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def session_view(
    db: Session,
    session: ResearchSession,
    *,
    access,
    authorization,
    run_cursor=None,
    run_limit=10,
) -> ResearchSessionView:
    from sqlalchemy import and_

    statement = select(ResearchRun).where(ResearchRun.session_id == session.id)
    if run_cursor is not None:
        anchor = owner_run(db, run_cursor, session.owner_user_id)
        if anchor.session_id != session.id:
            fail(
                "research_cursor_invalid",
                "Research history cursor belongs to another session.",
                422,
            )
        statement = statement.where(
            or_(
                ResearchRun.created_at < anchor.created_at,
                and_(
                    ResearchRun.created_at == anchor.created_at,
                    ResearchRun.id < anchor.id,
                ),
            )
        )
    rows = list(
        db.scalars(
            statement.order_by(
                ResearchRun.created_at.desc(), ResearchRun.id.desc()
            ).limit(run_limit + 1)
        )
    )
    latest = db.scalar(
        select(ResearchRun.status)
        .where(ResearchRun.session_id == session.id)
        .order_by(ResearchRun.created_at.desc(), ResearchRun.id.desc())
        .limit(1)
    )
    return ResearchSessionView(
        id=session.id,
        title=session.title,
        revision=session.revision,
        created_at=session.created_at,
        updated_at=session.updated_at,
        latest_run_status=latest,
        runs=[
            run_view(db, row, access=access, authorization=authorization)
            for row in rows[:run_limit]
        ],
        next_run_cursor=str(rows[run_limit - 1].id) if len(rows) > run_limit else None,
    )


def cancel_run(
    db: Session, *, run_id, user_id, expected_revision, access, authorization
):
    from app.models.ai_task_run import AITaskRun

    run = owner_run(db, run_id, user_id)
    # Match the AI worker's task -> resource lock order.
    task = db.scalar(
        select(AITaskRun).where(AITaskRun.id == run.ai_task_run_id).with_for_update()
    )
    run = owner_run(db, run_id, user_id, lock=True)
    # Stopping an owned run must remain possible after source access is lost.
    # This command discloses only its status, and cannot broaden the run's scope.
    if run.status in TERMINAL_RESEARCH or run.cancel_requested:
        return run
    run.cancel_requested = True
    run.revision += 1
    run.updated_at = utcnow()
    if task:
        task.metadata_json = {
            **(task.metadata_json or {}),
            "cancel_requested_at": utcnow().isoformat(),
        }
        db.add(task)
        record_audit(
            db,
            actor_user_id=user_id,
            action="research.run.cancel",
            resource_type="ai_task_run",
            resource_id=str(task.id),
            metadata={"research_run_id": str(run.id)},
        )
    db.add(run)
    return run
