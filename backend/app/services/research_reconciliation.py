"""Bounded maintenance for accepted research deadlines and lost deliveries."""

from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select, text

from app.models.ai_task_run import AITaskRun
from app.models.research import ResearchRun
from app.services.data_access_runtime import lock_data_policy_revision_for_derivation


RESEARCH_LOST_WORKER_GRACE = timedelta(seconds=60)
RESEARCH_RECONCILIATION_BATCH = 50
_ACTIVE_TASK_STATES = ("queued", "running")


def reconcile_research_runs(
    db,
    *,
    now: datetime,
    snapshot_available: bool,
    live_task_ids: set[str],
    live_run_ids: set,
    limit: int = RESEARCH_RECONCILIATION_BATCH,
) -> int:
    """Settle expired work without a consumer; replay only with liveness proof.

    An in-flight provider transaction owns its task/receipt locks. Skip it so a
    known paid completion can settle before maintenance terminalizes the run.
    This never changes the original deadline, a receipt, or other task types.
    """
    from app.services.ai_ops import finish_ai_task_run
    from app.services.ai_workflow_recovery import recover_stale_workflow

    stale_before = now - RESEARCH_LOST_WORKER_GRACE
    lost = and_(
        AITaskRun.status == "running",
        AITaskRun.updated_at < stale_before,
        AITaskRun.id.not_in(live_run_ids),
        or_(AITaskRun.celery_task_id.is_(None), AITaskRun.celery_task_id.not_in(live_task_ids)),
    )
    candidates = list(db.scalars(
        select(AITaskRun.id)
        .join(ResearchRun, ResearchRun.ai_task_run_id == AITaskRun.id)
        .where(
            AITaskRun.task_type == "research",
            AITaskRun.status.in_(_ACTIVE_TASK_STATES),
            AITaskRun.finished_at.is_(None),
            # Fixed server literals let prepared PostgreSQL plans use the active
            # deadline partial index; statuses are not caller-supplied values.
            text("research_runs.status IN ('queued','running')"),
            or_(
                ResearchRun.deadline_at.is_(None),
                ResearchRun.deadline_at <= now,
                and_(ResearchRun.deadline_at > now, lost) if snapshot_available else False,
            ),
        )
        .order_by(ResearchRun.deadline_at.asc().nulls_first(), ResearchRun.id)
        .limit(max(1, min(limit, RESEARCH_RECONCILIATION_BATCH)))
    ))
    finished = 0
    for identifier in candidates:
        lock_data_policy_revision_for_derivation(db)
        task = db.scalar(select(AITaskRun).where(
            AITaskRun.id == identifier,
        ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if task is None:
            db.commit()
            continue
        run = db.scalar(select(ResearchRun).where(
            ResearchRun.ai_task_run_id == task.id,
        ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if (
            run is None or run.status not in _ACTIVE_TASK_STATES
            or task.finished_at is not None or task.status not in _ACTIVE_TASK_STATES
            or task.task_type != "research"
        ):
            db.commit()
            continue
        if run.cancel_requested or (task.metadata_json or {}).get("cancel_requested_at"):
            finish_ai_task_run(db, run_id=task.id, status="skipped", reason="canceled")
            finished += 1
        elif run.deadline_at is None or run.deadline_at <= now:
            finish_ai_task_run(
                db,
                run_id=task.id,
                status="error",
                reason="research_deadline_missing" if run.deadline_at is None else "research_deadline_exceeded",
                error="Research stopped because its accepted elapsed-time allowance is unavailable or expired.",
            )
            finished += 1
        elif (
            snapshot_available and task.status == "running"
            and task.updated_at < stale_before and task.id not in live_run_ids
            and task.celery_task_id not in live_task_ids
        ):
            outcome = recover_stale_workflow(db, task)
            if outcome is None:
                finish_ai_task_run(
                    db,
                    run_id=task.id,
                    status="error",
                    reason="research_provider_recovery_blocked",
                    error="Interrupted research cannot be retried safely; inspect its retained provider receipt.",
                )
                finished += 1
            else:
                finished += outcome == "finished"
        db.commit()  # Release task/native ownership before the next bounded row.
    return finished
