"""Adopt legacy accepted work and recover only operations safe to resume."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.ai_daily_brief import AIDailyBrief
from app.models.ai_provider_attempt_receipt import AIProviderAttemptReceipt
from app.models.ai_task_run import AITaskRun
from app.models.ai_workflow import AIWorkflowDispatch
from app.models.item_ai_enrichment import ItemAIEnrichment
from app.services.ai_workflow_dispatch import register_ai_workflow


def adopt_legacy_workflows(db, *, limit: int):
    from app.services.data_access_runtime import lock_data_policy_revision_for_derivation
    lock_data_policy_revision_for_derivation(db)
    _settle_orphaned_research_tasks(db, limit=limit)
    workflow_type = AITaskRun.task_type.in_(
        ["item_enrichment", "team_assessment", "daily_brief", "reprocess", "research"]
    ) | (
        (AITaskRun.task_type == "connection_test")
        & AITaskRun.metadata_json["qualification"].as_boolean().is_(True)
    )
    runs = db.scalars(select(AITaskRun).outerjoin(
        AIWorkflowDispatch, AIWorkflowDispatch.run_id == AITaskRun.id
    ).where(
        workflow_type,
        AITaskRun.status.in_(["queued", "running"]), AITaskRun.finished_at.is_(None),
        AIWorkflowDispatch.run_id.is_(None),
        (AITaskRun.task_type != "daily_brief") | AITaskRun.parent_run_id.is_(None),
    ).order_by(AITaskRun.created_at, AITaskRun.id).limit(limit).with_for_update(of=AITaskRun, skip_locked=True))
    adopted = 0
    for run in runs:
        job = register_ai_workflow(db, run)
        if job is None:
            continue
        if run.celery_task_id:
            job.attempt_count = 1
            if run.status == "queued":
                job.state = "published"
        db.add(job)
        adopted += 1
    return adopted


def _settle_orphaned_research_tasks(db, *, limit):
    from app.models.research import ResearchRun
    from app.services.ai_ops import finish_ai_task_run
    orphans = list(db.scalars(select(AITaskRun).outerjoin(
        ResearchRun, ResearchRun.ai_task_run_id == AITaskRun.id,
    ).where(
        AITaskRun.task_type == "research", AITaskRun.status.in_(["queued", "running"]),
        AITaskRun.finished_at.is_(None), ResearchRun.id.is_(None),
    ).limit(limit).with_for_update(of=AITaskRun, skip_locked=True)))
    for task in orphans:
        finish_ai_task_run(db, run_id=task.id, status="error", reason="research_resource_unavailable",
                           error="The research owner or resource is no longer available.")
    return len(orphans)


def recover_stale_workflow(db, run: AITaskRun) -> str | None:
    """Caller has already checked worker liveness, age, cancellation and row lock."""
    from app.services.ai_ops import finish_ai_task_run
    from app.services.ai_reprocess import article_reprocess_parent, recalculate_reprocess_progress
    from app.services.ai_task_settlement import _provider_claim_matches
    if run.task_type == "report":
        return None
    job = db.get(AIWorkflowDispatch, run.id) or register_ai_workflow(db, run)
    if job is None:
        return None  # Inline backfill children belong to their parent's delivery.
    if article_reprocess_parent(run):
        recalculate_reprocess_progress(db, parent=run)
        if run.finished_at is not None:
            return "finished"
    if (run.task_type == "reprocess"
            and (run.metadata_json or {}).get("scope") == "daily_brief_backfill"):
        from app.services.ai_brief_recovery import backfill_recovery_is_blocked
        if backfill_recovery_is_blocked(db, run):
            finish_ai_task_run(
                db, run_id=run.id, status="error", reason="provider_recovery_blocked",
                error="Interrupted daily-brief provider work requires receipt reconciliation before retry.",
            )
            return "finished"
    resource = None
    if run.task_type == "item_enrichment" and run.item_id:
        resource = db.get(ItemAIEnrichment, run.item_id)
        resource_type, resource_id = "item_ai_enrichment", run.item_id
    elif run.task_type == "daily_brief" and run.daily_brief_id:
        resource = db.get(AIDailyBrief, run.daily_brief_id)
        resource_type, resource_id = "daily_brief", run.daily_brief_id
    if (resource is not None and resource.status == "ready"
            and isinstance((run.metadata_json or {}).get("provider_claim"), dict)
            and _provider_claim_matches(
        run, resource_type=resource_type, resource_id=resource_id,
        resource_updated_at=resource.updated_at,
    )):
        finish_ai_task_run(
            db, run_id=run.id, status="ready", reason="completion_recovered",
            model=resource.model, prompt_tokens=resource.prompt_tokens,
            completion_tokens=resource.completion_tokens, total_tokens=resource.total_tokens,
            latency_ms=resource.latency_ms,
        )
        return "finished"
    receipts = list(db.scalars(select(AIProviderAttemptReceipt).where(
        AIProviderAttemptReceipt.task_run_id_snapshot == run.id
    ).order_by(AIProviderAttemptReceipt.attempt_number)))
    from app.services.ai_extraction_sections import checkpointed_receipt_fingerprints
    checkpointed = (checkpointed_receipt_fingerprints(resource, run_id=run.id)
                    if run.task_type == "item_enrichment" else None)
    if run.task_type == "research":
        from app.services.research_provider import bound_research_run, research_checkpointed_fingerprints
        from app.models.research import ResearchStep
        from app.services.secret_storage import decrypt_json
        from app.services.ai_provider_client import AIIntegrationError
        try:
            _, research = bound_research_run(db, task_run_id=run.id)
            if research.status in {"ready", "error", "blocked", "canceled"}:
                finish_ai_task_run(
                    db, run_id=run.id,
                    status="ready" if research.status == "ready" else "skipped" if research.status == "canceled" else "error",
                    reason="canceled" if research.status == "canceled" else research.error_code or "research_completion_recovered",
                )
                return "finished"
            checkpointed = research_checkpointed_fingerprints(db, research)
            external_inflight = any(
                step.tool.startswith("external:")
                and step.status != "complete"
                and decrypt_json(step.payload_encrypted).get("tool_started")
                for step in db.scalars(select(ResearchStep).where(ResearchStep.run_id == research.id))
            )
        except (ValueError, TypeError, KeyError, AIIntegrationError):
            finish_ai_task_run(db, run_id=run.id, status="error", reason="research_resource_unavailable",
                               error="The research owner, resource or saved checkpoint is unavailable.")
            return "finished"
        if external_inflight:
            finish_ai_task_run(
                db, run_id=run.id, status="error", reason="research_external_outcome_unknown",
                error="Interrupted approved MCP tool I/O requires a new explicit research run.",
            )
            return "finished"
    if (run.metadata_json or {}).get("qualification") is True:
        from app.services.ai_qualification import qualification_checkpointed_fingerprints
        checkpointed = qualification_checkpointed_fingerprints(db, run.id)
    if not receipts and (run.metadata_json or {}).get("provider_claim") and checkpointed is None:
        return None  # Legacy provider work without a receipt has no safe replay proof.
    unresolved = [receipt for receipt in receipts if not (
        receipt.state == "succeeded" and checkpointed is not None
        and receipt.request_fingerprint in checkpointed
    )]
    if any(receipt.state in {"reserved", "ambiguous", "succeeded"} for receipt in unresolved):
        if run.task_type == "research":
            finish_ai_task_run(
                db, run_id=run.id, status="error", reason="research_provider_recovery_blocked",
                error="Interrupted research requires provider receipt reconciliation before another model request.",
            )
            return "finished"
        return None  # Existing settlement reports interruption; never replay paid I/O.
    if any(receipt.state == "failed" and not receipt.retryable for receipt in unresolved):
        return None
    # A new delivery fences delayed messages from a worker judged lost. The
    # logical run and all its provider-operation identities remain unchanged.
    delivery_id = str(uuid.uuid4())
    run.celery_task_id = delivery_id
    run.status, run.reason, run.worker_name = "queued", None, None
    run.metadata_json = {**dict(run.metadata_json or {}), "worker_recovery_requested_at": datetime.now(timezone.utc).isoformat()}
    job.state, job.delivery_id = "pending", delivery_id
    job.attempt_count = 0
    job.published_at = None
    job.claim_token = job.claim_expires_at = None
    job.next_attempt_at = datetime.now(timezone.utc)
    job.error = "worker_recovery_pending"
    if run.task_type == "research":
        from app.services.research_provider import bound_research_run
        _, research = bound_research_run(db, task_run_id=run.id)
        if research.status not in {"ready", "error", "blocked", "canceled"}:
            research.status = "queued"
            db.add(research)
    db.add(run)
    db.add(job)
    return "guarded"


def owns_pending_daily_brief(db, *, task_run_id, brief) -> bool:
    from app.services.ai_task_settlement import _provider_claim_matches
    run = db.get(AITaskRun, task_run_id) if task_run_id is not None else None
    return bool(run is not None and run.finished_at is None and run.status == "running"
        and not (run.metadata_json or {}).get("cancel_requested_at")
        and isinstance((run.metadata_json or {}).get("provider_claim"), dict)
        and _provider_claim_matches(run, resource_type="daily_brief", resource_id=brief.id,
                                    resource_updated_at=brief.updated_at))


def postpone_parent_reconciliation(db, *, run_id: uuid.UUID, now: datetime) -> bool:
    """Schedule a bounded fair parent pass without changing its worker heartbeat."""
    run = db.scalar(select(AITaskRun).where(AITaskRun.id == run_id).with_for_update()
                    .execution_options(populate_existing=True))
    if run is None or run.finished_at is not None or run.status != "running":
        return False
    job = db.get(AIWorkflowDispatch, run.id) or register_ai_workflow(db, run)
    if job is not None:
        job.next_attempt_at = now + timedelta(seconds=60)
        db.add(job)
    return True
