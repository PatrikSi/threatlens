import logging
import time

from celery import Celery
from celery.schedules import crontab
from celery.signals import setup_logging, task_postrun, task_prerun, worker_init, worker_process_init
from kombu import Queue

from app.core.config import get_settings
from app.core.worker_queues import (
    QUEUE_AI,
    QUEUE_AI_REPORTS,
    QUEUE_AI_REPORTS_EDITORIAL,
    QUEUE_DEFAULT,
    QUEUE_EXPORTS,
    QUEUE_INGEST,
    QUEUE_LIFECYCLE,
    QUEUE_MAINTENANCE,
    QUEUE_NOTIFICATIONS,
    QUEUE_PROCESSING,
)
from app.core.logging_config import (
    configure_logging,
    log_configuration_summary,
    reset_log_context,
    set_log_context,
    verbose_logging_enabled,
)

settings = get_settings()
logger = logging.getLogger("threatlens.worker")
_TASK_CONTEXT_TOKEN_ATTRIBUTE = "_threatlens_log_context_token"
_TASK_STARTED_AT_ATTRIBUTE = "_threatlens_task_started_at"


@worker_init.connect
def attest_worker_data_policy_routes(**_kwargs) -> None:
    # Validate the installed API code before preforking, so every child and the
    # solo pool have the same immutable governance evidence as the API process.
    # The shared registry builds no middleware, application lifespan or DB session.
    try:
        from app.core.data_policy_route_attestation import (
            install_canonical_route_governance_attestation,
        )

        install_canonical_route_governance_attestation()
    except Exception as exc:
        logger.critical("worker_data_policy_attestation_failed error_type=%s", type(exc).__name__)
        # Celery signals swallow ordinary Exceptions. Abort rather than start a
        # worker that cannot safely rebuild credential-bound handling authority.
        raise SystemExit("Worker startup requires valid data-policy route governance.") from exc


@worker_process_init.connect
def reset_inherited_database_pool(**_kwargs) -> None:
    from app.db.session import engine

    # A prefork child must never reuse a socket opened by its parent. Closing
    # parent-owned sockets here would disrupt the parent's active transaction.
    engine.dispose(close=False)


@setup_logging.connect
def configure_celery_logging(**_kwargs) -> None:
    configure_logging(settings)
    log_configuration_summary(settings)


@task_prerun.connect
def add_task_log_context(
    *,
    task_id: str | None = None,
    task=None,
    args=None,
    kwargs=None,
    **_signal_kwargs,
) -> None:
    if task is None:
        return

    task_name = str(getattr(task, "name", None) or type(task).__name__)
    request = getattr(task, "request", None)
    queue = _task_queue(request)
    token = set_log_context(task_id=task_id, task_name=task_name)
    if request is not None:
        setattr(request, _TASK_CONTEXT_TOKEN_ATTRIBUTE, token)
        setattr(request, _TASK_STARTED_AT_ATTRIBUTE, time.perf_counter())

    if verbose_logging_enabled(settings):
        logger.debug(
            "task_started positional_arg_count=%s keyword_keys=%s",
            len(args or ()),
            sorted(str(key) for key in (kwargs or {}).keys()),
            extra={"task_id": task_id, "task_name": task_name, "queue": queue},
        )


@task_postrun.connect
def complete_task_log_context(
    *,
    task_id: str | None = None,
    task=None,
    state: str | None = None,
    **_signal_kwargs,
) -> None:
    if task is None:
        return

    request = getattr(task, "request", None)
    started_at = getattr(request, _TASK_STARTED_AT_ATTRIBUTE, None)
    duration_ms = (
        (time.perf_counter() - started_at) * 1000
        if isinstance(started_at, (int, float))
        else None
    )
    task_name = str(getattr(task, "name", None) or type(task).__name__)
    if verbose_logging_enabled(settings):
        logger.debug(
            "task_complete state=%s",
            state or "unknown",
            extra={
                "task_id": task_id,
                "task_name": task_name,
                "queue": _task_queue(request),
                "duration_ms": round(duration_ms, 2)
                if duration_ms is not None
                else None,
            },
        )

    token = getattr(request, _TASK_CONTEXT_TOKEN_ATTRIBUTE, None)
    try:
        if token is not None:
            reset_log_context(token)
    finally:
        for attribute in (_TASK_CONTEXT_TOKEN_ATTRIBUTE, _TASK_STARTED_AT_ATTRIBUTE):
            if request is not None and hasattr(request, attribute):
                delattr(request, attribute)


def _task_queue(request) -> str | None:
    delivery_info = getattr(request, "delivery_info", None)
    if not isinstance(delivery_info, dict):
        return None
    queue = delivery_info.get("routing_key") or delivery_info.get("exchange")
    return str(queue) if queue else None


TASK_ROUTES = {
    "app.tasks.indicator_publication_tasks.reconcile_publications": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.automation_tasks.reconcile_automation_executions": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.team_assessment_tasks.generate_team_assessment": {"queue": QUEUE_AI},
    "app.tasks.research_tasks.generate_research": {"queue": QUEUE_AI},
    "app.tasks.processing_tasks.execute_processing_work": {"queue": QUEUE_PROCESSING},
    "app.tasks.processing_tasks.dispatch_processing_work": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.export_tasks.generate_export_job": {"queue": QUEUE_EXPORTS},
    "app.tasks.export_tasks.dispatch_export_jobs": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.feed_tasks.fetch_feed": {"queue": QUEUE_INGEST},
    "app.tasks.feed_tasks.backfill_feed_metadata": {"queue": QUEUE_INGEST},
    "app.tasks.feed_tasks.dispatch_due_feeds": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.feed_tasks.dispatch_feed_metadata_backfill": {
        "queue": QUEUE_MAINTENANCE
    },
    "app.tasks.feed_tasks.dispatch_unclassified_items": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.classify_item": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.dispatch_items_missing_articles": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.fetch_article": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.dispatch_items_missing_iocs": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.extract_item_iocs": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.reapply_recent_item_tags": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.repair_pending_item_tags": {"queue": QUEUE_PROCESSING},
    "app.tasks.feed_tasks.dispatch_new_item_notification_webhooks": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_alert_match_notification_webhooks": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_feed_failing_notification_webhooks": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_webhook_failed_notification_webhooks": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_daily_digest_notification_webhooks": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_smtp_new_item_notification": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_smtp_alert_match_notification": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_smtp_feed_failing_notification": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_smtp_webhook_failed_notification": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_pending_notification_webhook_deliveries": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.process_notification_webhook_deliveries": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.route_integration_event": {"queue": QUEUE_NOTIFICATIONS},
    "app.tasks.feed_tasks.dispatch_pending_integration_events": {
        "queue": QUEUE_MAINTENANCE
    },
    "app.tasks.feed_tasks.process_integration_deliveries": {
        "queue": QUEUE_NOTIFICATIONS
    },
    "app.tasks.feed_tasks.dispatch_pending_integration_deliveries": {
        "queue": QUEUE_MAINTENANCE
    },
    "app.tasks.feed_tasks.maintain_integration_delivery_history": {
        "queue": QUEUE_MAINTENANCE
    },
    "app.tasks.feed_tasks.dispatch_items_missing_ai_enrichment": {"queue": QUEUE_AI},
    "app.tasks.feed_tasks.generate_item_ai_enrichment": {"queue": QUEUE_AI},
    "app.tasks.feed_tasks.dispatch_daily_ai_brief_generation": {"queue": QUEUE_AI},
    "app.tasks.feed_tasks.backfill_daily_ai_briefs": {"queue": QUEUE_AI},
    "app.tasks.feed_tasks.reprocess_recent_ai_items": {"queue": QUEUE_AI},
    "app.tasks.feed_tasks.generate_intelligence_report": {"queue": QUEUE_AI_REPORTS_EDITORIAL},
    "app.tasks.feed_tasks.dispatch_due_report_schedules": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.feed_tasks.dispatch_pending_report_tasks": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.feed_tasks.reconcile_ai_task_runs": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.feed_tasks.record_beat_heartbeat": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.history_maintenance_tasks.maintain_application_history": {
        "queue": QUEUE_MAINTENANCE
    },
    "app.tasks.lifecycle_tasks.dispatch_due_lifecycle_runs": {
        "queue": QUEUE_LIFECYCLE
    },
    "app.tasks.lifecycle_tasks.execute_lifecycle_run": {"queue": QUEUE_LIFECYCLE},
    "app.tasks.lifecycle_tasks.run_lifecycle_housekeeping": {
        "queue": QUEUE_LIFECYCLE
    },
    "app.tasks.ai_qualification_tasks.generate_ai_qualification": {"queue": QUEUE_AI},
    "app.tasks.team_hunt_review_tasks.dispatch_hunt_review_reminders": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.publication_distribution_tasks.reconcile_distribution": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.mcp_oauth_tasks.maintain_mcp_authorization": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.ai_workflow_tasks.dispatch_pending_ai_workflows": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.alert_tasks.process_alert_evaluation": {"queue": QUEUE_PROCESSING},
    "app.tasks.alert_tasks.dispatch_pending_alert_evaluations": {
        "queue": QUEUE_MAINTENANCE
    },
    "app.tasks.alert_tasks.maintain_alert_history": {"queue": QUEUE_MAINTENANCE},
    "app.tasks.system_health_tasks.collect_system_health_sample": {
        "queue": QUEUE_MAINTENANCE
    },
}

celery_app = Celery(
    "threatlens",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.tasks.mcp_oauth_tasks",
        "app.tasks.publication_distribution_tasks",
        "app.tasks.team_hunt_review_tasks",
        "app.tasks.ai_qualification_tasks",
        "app.tasks.export_tasks",
        "app.tasks.processing_tasks",
        "app.tasks.feed_tasks",
        "app.tasks.ai_workflow_tasks",
        "app.tasks.team_assessment_tasks",
        "app.tasks.research_tasks",
        "app.tasks.history_maintenance_tasks",
        "app.tasks.automation_tasks",
        "app.tasks.indicator_publication_tasks",
        "app.tasks.alert_tasks",
        "app.tasks.system_health_tasks",
        "app.tasks.lifecycle_tasks",
    ],
)

celery_app.conf.update(
    # Completion and progress live in application rows. Avoid unused Redis
    # result subscriptions, including their reconnect/finalizer failure path.
    task_ignore_result=True,
    task_store_errors_even_if_ignored=False,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    beat_scheduler="app.tasks.bounded_beat:BoundedCanaryScheduler",
    enable_utc=True,
    task_default_queue=QUEUE_DEFAULT,
    task_queues=(
        Queue(QUEUE_DEFAULT),
        Queue(QUEUE_INGEST),
        Queue(QUEUE_PROCESSING),
        Queue(QUEUE_EXPORTS),
        Queue(QUEUE_NOTIFICATIONS),
        Queue(QUEUE_AI),
        Queue(QUEUE_AI_REPORTS),
        Queue(QUEUE_AI_REPORTS_EDITORIAL),
        Queue(QUEUE_MAINTENANCE),
        Queue(QUEUE_LIFECYCLE),
    ),
    task_routes=TASK_ROUTES,
    worker_prefetch_multiplier=1,
    broker_transport_options={
        "visibility_timeout": settings.celery_visibility_timeout_seconds
    },
    result_backend_transport_options={
        "visibility_timeout": settings.celery_visibility_timeout_seconds
    },
    visibility_timeout=settings.celery_visibility_timeout_seconds,
    beat_schedule={
        "mcp-authorization-retention": {
            "task": "app.tasks.mcp_oauth_tasks.maintain_mcp_authorization",
            "schedule": 60.0,
            "options": {"queue": QUEUE_MAINTENANCE},
        },
        "publication-distribution": {"task": "app.tasks.publication_distribution_tasks.reconcile_distribution", "schedule": 60.0, "options": {"queue": QUEUE_MAINTENANCE}},
        "hunt-review-reminders": {"task": "app.tasks.team_hunt_review_tasks.dispatch_hunt_review_reminders", "schedule": 60.0, "options": {"queue": QUEUE_MAINTENANCE}},
        "reconcile-reviewed-publications": {
            "task": "app.tasks.indicator_publication_tasks.reconcile_publications",
            "schedule": 60.0,
            "options": {"queue": QUEUE_MAINTENANCE},
        },
        "reconcile-automation-executions": {
            "task": "app.tasks.automation_tasks.reconcile_automation_executions",
            "schedule": 60.0,
            "options": {"queue": QUEUE_MAINTENANCE},
        },
        "dispatch-export-jobs": {
            "task": "app.tasks.export_tasks.dispatch_export_jobs",
            "schedule": 30.0,
        },
        "dispatch-due-feeds": {
            "task": "app.tasks.feed_tasks.dispatch_due_feeds",
            "schedule": 60.0,
        },
        "dispatch-processing-work": {
            "task": "app.tasks.processing_tasks.dispatch_processing_work",
            "schedule": 30.0,
        },
        "dispatch-items-missing-ai-enrichment": {
            "task": "app.tasks.feed_tasks.dispatch_items_missing_ai_enrichment",
            "schedule": 300.0,
        },
        "dispatch-feed-metadata-backfill": {
            "task": "app.tasks.feed_tasks.dispatch_feed_metadata_backfill",
            "schedule": 600.0,
        },
        "dispatch-daily-digest-notifications": {
            "task": "app.tasks.feed_tasks.dispatch_daily_digest_notification_webhooks",
            "schedule": 300.0,
        },
        "dispatch-pending-notification-webhooks": {
            "task": "app.tasks.feed_tasks.dispatch_pending_notification_webhook_deliveries",
            "schedule": 60.0,
        },
        "dispatch-pending-integration-events": {
            "task": "app.tasks.feed_tasks.dispatch_pending_integration_events",
            "schedule": 10.0,
        },
        "dispatch-pending-integration-deliveries": {
            "task": "app.tasks.feed_tasks.dispatch_pending_integration_deliveries",
            "schedule": 10.0,
        },
        "dispatch-due-lifecycle-runs": {
            "task": "app.tasks.lifecycle_tasks.dispatch_due_lifecycle_runs",
            "schedule": 60.0,
        },
        "run-lifecycle-housekeeping": {
            "task": "app.tasks.lifecycle_tasks.run_lifecycle_housekeeping",
            "schedule": 900.0,
        },
        "dispatch-pending-alert-evaluations": {
            "task": "app.tasks.alert_tasks.dispatch_pending_alert_evaluations",
            "schedule": 30.0,
        },
        "dispatch-daily-ai-brief-generation": {
            "task": "app.tasks.feed_tasks.dispatch_daily_ai_brief_generation",
            "schedule": crontab(minute="*"),
        },
        "dispatch-due-report-schedules": {
            "task": "app.tasks.feed_tasks.dispatch_due_report_schedules",
            "schedule": 60.0,
        },
        "dispatch-pending-report-tasks": {
            "task": "app.tasks.feed_tasks.dispatch_pending_report_tasks",
            "schedule": 30.0,
        },
        "dispatch-pending-ai-workflows": {
            "task": "app.tasks.ai_workflow_tasks.dispatch_pending_ai_workflows",
            "schedule": 30.0,
        },
        "reconcile-ai-task-runs": {
            "task": "app.tasks.feed_tasks.reconcile_ai_task_runs",
            "schedule": 300.0,
        },
        "record-beat-heartbeat": {
            "task": "app.tasks.feed_tasks.record_beat_heartbeat",
            "schedule": float(settings.beat_heartbeat_interval_seconds),
        },
        "collect-system-health-sample": {
            "task": "app.tasks.system_health_tasks.collect_system_health_sample",
            "schedule": 300.0,
        },
        **{
            f"record-{queue_name}-execution-canary": {
                "task": (
                    "app.tasks.system_health_tasks.record_queue_execution_canary"
                ),
                "schedule": float(settings.beat_heartbeat_interval_seconds),
                "args": (queue_name,),
                "options": {
                    "queue": queue_name,
                    "expires": min(
                        float(settings.beat_heartbeat_stale_after_seconds),
                        float(settings.beat_heartbeat_interval_seconds * 2),
                    ),
                },
            }
            for queue_name in (
                QUEUE_DEFAULT,
                QUEUE_INGEST,
                QUEUE_PROCESSING,
                QUEUE_EXPORTS,
                QUEUE_NOTIFICATIONS,
                QUEUE_MAINTENANCE,
                QUEUE_LIFECYCLE,
                *((QUEUE_AI, QUEUE_AI_REPORTS, QUEUE_AI_REPORTS_EDITORIAL) if settings.ai_enabled else ()),
            )
        },
    },
)
