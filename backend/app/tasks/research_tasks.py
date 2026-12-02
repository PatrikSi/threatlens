"""Durable native research work on the existing AI queue."""

import logging
import uuid

from starlette.exceptions import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.ai_task_run import AITaskRun
from app.services import ai_ops
from app.services.ai_execution_ownership import AIExecutionSuperseded, ai_worker_execution
from app.services.ai_egress_data_policy import AIEgressPolicyError
from app.services.ai_provider_client import AIIntegrationError
from app.services.ai_workflow_dispatch import AIWorkflowDeferred, defer_ai_workflow_run
from app.services.data_access_policy import DataPolicyError
from app.services.data_access_runtime import lock_data_policy_revision_for_derivation
from app.services.export_job_access import ExportJobAccessDenied
from app.services.research_provider import bound_research_run
from app.services.research_runtime import ResearchRunStopped, generate_research_run, settle_research_run
from app.services.research_tools import ResearchToolError
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.research_tasks.generate_research", bind=True, acks_late=True, reject_on_worker_lost=True)
@ai_worker_execution
def generate_research(self, task_run_id: str, actor_user_id: str | None = None):
    # Persisted ownership is authoritative; broker actor fields cannot retarget it.
    try:
        identifier = uuid.UUID(task_run_id)
    except (ValueError, TypeError):
        return {"status": "skipped", "reason": "invalid_identifier"}
    with SessionLocal() as db:
        started = ai_ops.start_ai_task_run(
            db, run_id=identifier, worker_name=getattr(self.request, "hostname", None),
            celery_task_id=getattr(self.request, "id", None),
        )
        active = (
            started is not None and started.task_type == "research"
            and started.status == "running"
            and started.celery_task_id == getattr(self.request, "id", None)
        )
        if active:
            try:
                bound_research_run(db, task_run_id=identifier)
            except AIIntegrationError:
                db.rollback()
                return _settle_orphan(db, identifier, self.request)
        stop = ai_ops.ai_task_run_stop_reason(started)
        db.commit()
        if not active or stop:
            return {"status": "skipped", "reason": stop or "run_not_available"}
        try:
            return generate_research_run(db, task_run_id=identifier)
        except AIExecutionSuperseded:
            raise
        except AIWorkflowDeferred as exc:
            db.rollback()
            task, run = bound_research_run(db, task_run_id=identifier)
            if defer_ai_workflow_run(db, run_id=identifier, reason=exc.reason, retry_after_seconds=exc.retry_after_seconds):
                run.status = "queued"
                db.add(run)
            db.commit()
            return {"status": "queued", "reason": exc.reason}
        except ResearchRunStopped as exc:
            outcome, code, message = exc.status, exc.code, str(exc)
        except ResearchToolError as exc:
            outcome, code, message = "blocked", exc.code, str(exc)
        except HTTPException as exc:
            if getattr(exc, "error_code", None) == "research_deadline_exceeded":
                outcome, code, message = "blocked", "research_deadline_exceeded", "Research reached its accepted elapsed-time limit."
            else:
                outcome, code, message = "blocked", "research_authority_changed", "Research stopped because its initiating authority or selected evidence changed."
        except (DataPolicyError, ExportJobAccessDenied):
            outcome, code, message = "blocked", "research_authority_changed", "Research stopped because its initiating authority or selected evidence changed."
        except AIEgressPolicyError:
            outcome, code, message = "blocked", "research_authority_changed", "Research stopped because its initiating authority, evidence or provider execution policy changed."
        except AIIntegrationError as exc:
            outcome = "blocked" if exc.provider_io_outcome in {"ambiguous", "reserved"} or "replay" in type(exc).__name__.lower() else "error"
            code, message = "research_provider_failed", "Research could not complete its model request. Inspect its durable provider receipt before starting another run."
        except (ValidationError, ValueError, TypeError, KeyError):
            outcome, code, message = "blocked", "research_checkpoint_invalid", "Stored research or model output could not be verified safely."
        except Exception as exc:
            logger.error("research_failed run_id=%s error_type=%s", identifier, type(exc).__name__)
            outcome, code, message = "error", "research_execution_failed", "Research could not finish. An administrator can inspect its request reference."
        db.rollback()
        try:
            return settle_research_run(db, task_run_id=identifier, status=outcome, code=code, message=message)
        except AIEgressPolicyError:
            db.rollback()
            return _settle_orphan(db, identifier, self.request)


def _settle_orphan(db, identifier, request):
    # Rollback released the failed entry claim. Reclaim under canonical policy
    # ordering, preserving delivery fencing while terminalizing only the task.
    lock_data_policy_revision_for_derivation(db)
    task = db.scalar(select(AITaskRun).where(AITaskRun.id == identifier).with_for_update().execution_options(populate_existing=True))
    if task is None:
        db.rollback()
        return {"status": "skipped", "reason": "run_not_available"}
    from app.services.ai_execution_ownership import require_ai_execution
    require_ai_execution(task, allow_unassigned=True)
    if task.celery_task_id is None:
        task = ai_ops.start_ai_task_run(
            db, run_id=identifier, worker_name=getattr(request, "hostname", None),
            celery_task_id=getattr(request, "id", None),
        )
        if task is None:
            db.rollback()
            return {"status": "skipped", "reason": "run_not_available"}
    require_ai_execution(task)
    ai_ops.finish_ai_task_run(
        db, run_id=identifier, status="error", reason="research_resource_unavailable",
        error="The research owner or resource is no longer available.",
    )
    db.commit()
    return {"status": "error", "reason": "research_resource_unavailable"}
