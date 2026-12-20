"""Durable provider outcome transitions, separate from authorization and I/O.

Each transition preserves receipt -> task-event -> usage -> progress ordering.
Commit and stage adapters stay caller supplied so execution ownership remains
with the original worker transaction; this module never issues provider calls.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace

from sqlalchemy.orm import Session

from app.services.ai_config import ActiveAISettings
from app.services.ai_egress_data_policy import AIEgressAuthorization, mark_ai_egress_provider_io_state
from app.services.ai_failure_categories import provider_usage_identity
from app.services.ai_ops import record_ai_task_event
from app.services.ai_provider_attempts import AIProviderAttemptReservation, settle_ai_provider_attempt
from app.services.ai_provider_client import AICompletionResult, AIIntegrationError, AI_PROVIDER_IO_NOT_SENT


@dataclass(frozen=True, slots=True)
class ProviderAttemptSettlement:
    active: ActiveAISettings
    feature_type: str
    item_id: uuid.UUID | None
    daily_brief_id: uuid.UUID | None
    report_id: uuid.UUID | None
    task_run_id: uuid.UUID | None
    authorization: AIEgressAuthorization
    reservation: AIProviderAttemptReservation | None
    request_fingerprint: str
    provider_attempts: int
    attempt: int
    max_attempts: int
    request_max_tokens: int


def settle_failed_provider_attempt(
    db: Session, *, context: ProviderAttemptSettlement, error: AIIntegrationError,
    should_retry: bool, next_request_max_tokens: int, payload: dict[str, object],
    record_usage_event: Callable[..., None], commit_progress: Callable[[], None],
) -> None:
    active = context.active
    feature_type = context.feature_type
    item_id = context.item_id
    daily_brief_id = context.daily_brief_id
    report_id = context.report_id
    task_run_id = context.task_run_id
    authorization = context.authorization
    reservation = context.reservation
    request_fingerprint = context.request_fingerprint
    provider_attempts = context.provider_attempts
    exc = error
    mark_ai_egress_provider_io_state(
        db,
        authorization=authorization,
        state=(
            "not_sent"
            if exc.provider_io_outcome == AI_PROVIDER_IO_NOT_SENT
            else "sent"
        ),
        attempt_count=provider_attempts,
    )
    if reservation is not None:
        settle_ai_provider_attempt(
            db,
            receipt_id=reservation.receipt_id,
            request_fingerprint=request_fingerprint,
            state="failed",
            io_outcome=exc.provider_io_outcome,
            retryable=should_retry,
            reservation_generation=reservation.reservation_generation,
            next_max_tokens=(
                next_request_max_tokens if should_retry else None
            ),
        )
        record_provider_attempt_settled_event(
            db,
            task_run_id=task_run_id,
            reservation=reservation,
            outcome="failed",
            io_outcome=exc.provider_io_outcome,
            retryable=should_retry,
        )
    if task_run_id is not None:
        record_ai_task_event(
            db,
            run_id=task_run_id,
            event_type=(
                "provider_exchange_retry"
                if should_retry
                else "provider_exchange_failed"
            ),
            message=str(exc),
            payload={
                **payload,
                **receipt_event_payload(reservation),
            },
        )
    record_usage_event(
        db,
        feature_type=feature_type,
        success=False,
        provider=active.provider_type,
        model=active.model,
        item_id=item_id,
        daily_brief_id=daily_brief_id,
        report_id=report_id,
        task_run_id=task_run_id,
        error=str(exc),
        **provider_usage_identity(active),
        failure_category=exc.failure_category,
        provider_io_outcome=exc.provider_io_outcome,
        prompt_tokens=exc.prompt_tokens,
        completion_tokens=exc.completion_tokens,
        total_tokens=exc.total_tokens,
        latency_ms=exc.latency_ms,
    )
    commit_progress()


def settle_successful_provider_attempt(
    db: Session, *, context: ProviderAttemptSettlement, completion: AICompletionResult,
    record_usage_event: Callable[..., None], build_provider_exchange_payload: Callable[..., dict],
    store_stage: Callable[[AICompletionResult], None], commit_progress: Callable[[], None],
) -> None:
    active = context.active
    feature_type = context.feature_type
    item_id = context.item_id
    daily_brief_id = context.daily_brief_id
    report_id = context.report_id
    task_run_id = context.task_run_id
    authorization = context.authorization
    reservation = context.reservation
    request_fingerprint = context.request_fingerprint
    provider_attempts = context.provider_attempts
    attempt = context.attempt
    max_attempts = context.max_attempts
    request_max_tokens = context.request_max_tokens
    mark_ai_egress_provider_io_state(
        db,
        authorization=authorization,
        state="sent",
        attempt_count=provider_attempts,
    )
    if reservation is not None:
        settle_ai_provider_attempt(
            db,
            receipt_id=reservation.receipt_id,
            request_fingerprint=request_fingerprint,
            state="succeeded",
            io_outcome="response_received",
            retryable=False,
            reservation_generation=reservation.reservation_generation,
        )
        record_provider_attempt_settled_event(
            db,
            task_run_id=task_run_id,
            reservation=reservation,
            outcome="succeeded",
            io_outcome="response_received",
            retryable=False,
        )
    if task_run_id is not None:
        provider_exchange_payload = {
            **build_provider_exchange_payload(
                request_url=completion.request_url,
                request_payload=completion.request_payload,
                response_body=completion.response_body,
                response_json=completion.response_json,
                status_code=completion.status_code,
                finish_reason=completion.finish_reason,
            ),
            "attempt": attempt,
            "max_attempts": max_attempts,
            "requested_max_tokens": request_max_tokens,
            **receipt_event_payload(reservation),
        }
        record_ai_task_event(
            db,
            run_id=task_run_id,
            event_type="provider_exchange",
            payload=provider_exchange_payload,
        )

    record_usage_event(
        db,
        feature_type=feature_type,
        success=True,
        **provider_usage_identity(active),
        provider_io_outcome="response_received",
        provider=completion.provider,
        model=completion.model,
        item_id=item_id,
        daily_brief_id=daily_brief_id,
        report_id=report_id,
        task_run_id=task_run_id,
        prompt_tokens=completion.prompt_tokens,
        completion_tokens=completion.completion_tokens,
        total_tokens=completion.total_tokens,
        latency_ms=completion.latency_ms,
    )
    store_stage(replace(completion, attempt_count=provider_attempts))
    commit_progress()


def record_provider_attempt_settled_event(
    db: Session,
    *,
    task_run_id: uuid.UUID | None,
    reservation: AIProviderAttemptReservation,
    outcome: str,
    io_outcome: str,
    retryable: bool,
) -> None:
    if task_run_id is None:
        return
    record_ai_task_event(
        db,
        run_id=task_run_id,
        event_type="provider_exchange_settled",
        payload={
            **receipt_event_payload(reservation),
            "attempt": reservation.attempt_number,
            "outcome": outcome,
            "provider_io_outcome": io_outcome,
            "retryable": retryable,
        },
    )


def receipt_event_payload(
    reservation: AIProviderAttemptReservation | None,
) -> dict[str, object]:
    if reservation is None:
        return {}
    return {
        "receipt_id": str(reservation.receipt_id),
        "operation_id": str(reservation.operation_id),
        "reservation_generation": reservation.reservation_generation,
    }
