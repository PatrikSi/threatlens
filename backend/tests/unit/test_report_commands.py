"""Shared report acceptance keeps durable evidence, policy and retry identity."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.ai_task_run import AITaskRun
from app.models.audit_log import AuditLog
from app.models.report import Report
from app.models.report_source_item import ReportSourceItem
from app.api.routes import reports as report_routes
from app.schemas.reports import ReportCreateRequest
from app.services import report_commands
from app.services.ai_config import load_active_ai_settings
from app.services.ai_egress_data_policy import AIEgressPolicyError
from app.services.authorization import authorization_context_for_user
from app.services.data_access_policy import data_access_context_for_authorization
from app.services.export_job_access import ExportJobAccessDenied
from app.services.report_command_authority import (
    AUTHORITY_METADATA_KEY,
    authorize_report_command_run,
    authorize_report_command_status,
    capture_report_command_authority,
)
from app.services.report_idempotency import build_report_create_identity
from app.services.report_sources import filters_for_report_period
from app.services.secret_storage import decrypt_json, encrypt_json, is_encrypted_json
from tests.integration.test_mcp_read_service import _item
from tests.unit.test_report_command_authority import _token_authority


@pytest.fixture
def command_context(db_session, seed_users, monkeypatch):
    user = seed_users["analyst"]
    item = _item(db_session, text="Observed defensive evidence supporting this report.")
    token, authority, _ = _token_authority(db_session, user)
    active = replace(
        load_active_ai_settings(db_session),
        ai_enabled=True, ai_configured=True, reporting_enabled=True,
    )
    monkeypatch.setattr(report_commands, "_active_reporting_settings", lambda _db: active)
    authorization = authorization_context_for_user(db_session, user, credential_scopes=token.scopes)
    access = data_access_context_for_authorization(db_session, authorization)
    now = datetime.now(timezone.utc)
    payload = ReportCreateRequest(
        title="Shared report command", period_start=now - timedelta(days=1),
        period_end=now, sections=[{"key": "executive_summary", "title": "Executive Summary"}],
    )
    return {
        "principal": user, "authorization": authorization, "data_access": access,
        "payload": payload, "authority": authority, "token": token, "item": item,
    }


def _queue(db, context, *, key="shared-command", bound=True, **kwargs):
    return report_commands.queue_report_command(
        db, principal=context["principal"], authorization=context["authorization"],
        data_access=context["data_access"], payload=kwargs.pop("payload", context["payload"]),
        idempotency_key=key,
        initiating_authority=context["authority"] if bound else None,
        **kwargs,
    )


def test_shared_acceptance_commits_evidence_task_and_audit_before_dispatch(db_session, command_context):
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    assert accepted.created
    assert accepted.report.status == accepted.task_run.status == "queued"
    assert accepted.task_run.report_id == accepted.report.id
    assert accepted.report.request_task_run_id == accepted.task_run.id
    assert accepted.task_run.dispatch_next_attempt_at is not None
    assert accepted.report.publication_status == "draft"
    assert db_session.scalar(select(func.count()).select_from(ReportSourceItem).where(
        ReportSourceItem.report_id == accepted.report.id,
    )) == 1
    assert db_session.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "reports.generate.queue",
        AuditLog.resource_id == str(accepted.report.id),
    )) == 1
    sealed = accepted.task_run.metadata_json[AUTHORITY_METADATA_KEY]
    assert is_encrypted_json(sealed)
    binding = decrypt_json(sealed)
    assert binding["task_run_id"] == str(accepted.task_run.id)
    assert binding["report_id"] == str(accepted.report.id)
    assert binding["sources"][0][0] == str(command_context["item"].id)
    authorize_report_command_run(db_session, run_id=accepted.task_run.id, report_id=accepted.report.id)


def test_replayed_command_preserves_task_and_does_not_repeat_acceptance_audit(db_session, command_context):
    first = _queue(db_session, command_context, force_review=True, no_delivery=True)
    second = _queue(db_session, command_context, force_review=True, no_delivery=True)
    assert not second.created
    assert (second.report.id, second.task_run.id) == (first.report.id, first.task_run.id)
    assert db_session.scalar(select(func.count()).select_from(Report)) == 1
    assert db_session.scalar(select(func.count()).select_from(AITaskRun)) == 1
    assert db_session.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "reports.generate.queue",
    )) == 1


def test_idempotency_binds_command_policy_and_initiating_credential(db_session, command_context):
    _queue(db_session, command_context, force_review=True, no_delivery=True)
    with pytest.raises(HTTPException) as changed_policy:
        _queue(db_session, command_context, force_review=True, no_delivery=False)
    assert changed_policy.value.status_code == 409
    db_session.rollback()
    token, authority, _ = _token_authority(db_session, command_context["principal"])
    changed = {**command_context, "authority": authority, "token": token}
    with pytest.raises(HTTPException) as changed_credential:
        _queue(db_session, changed, force_review=True, no_delivery=True)
    assert changed_credential.value.status_code == 409


def test_draft_policy_forces_review_and_suppresses_requested_delivery(db_session, command_context):
    payload = command_context["payload"].model_copy(update={"deliver_when_ready": True})
    accepted = _queue(db_session, command_context, payload=payload, force_review=True, no_delivery=True)
    assert accepted.report.review_required is True
    assert accepted.report.delivery_requested is False
    assert payload.deliver_when_ready is True


def test_bound_draft_requires_durable_retry_identity(db_session, command_context):
    with pytest.raises(HTTPException) as failure:
        _queue(db_session, command_context, key=None, force_review=True, no_delivery=True)
    assert failure.value.status_code == 400
    assert db_session.scalar(select(func.count()).select_from(Report)) == 0


def test_ordinary_command_retains_existing_request_fingerprint(db_session, command_context):
    accepted = _queue(db_session, command_context, bound=False)
    payload = command_context["payload"]
    normalized = payload.model_copy(update={"filters": filters_for_report_period(
        payload.filters, period_start=payload.period_start, period_end=payload.period_end,
    )})
    identity = build_report_create_identity("shared-command", payload=normalized)
    assert accepted.report.request_fingerprint == identity.fingerprint
    assert AUTHORITY_METADATA_KEY not in accepted.task_run.metadata_json
    authorize_report_command_run(db_session, run_id=accepted.task_run.id, report_id=accepted.report.id)


@pytest.mark.parametrize("transition", ["revoked", "expired", "delivery_enabled", "review_disabled", "source_deleted", "source_reassigned", "snapshot_removed", "plaintext_snapshot", "wrong_run"])
def test_bound_worker_denies_changed_credential_source_policy_or_binding(
    db_session, command_context, transition,
):
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    if transition == "revoked":
        command_context["token"].revoked_at = datetime.now(timezone.utc)
    elif transition == "expired":
        command_context["token"].expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    elif transition == "delivery_enabled":
        accepted.report.delivery_requested = True
    elif transition == "review_disabled":
        accepted.report.review_required = False
    elif transition == "source_deleted":
        db_session.delete(command_context["item"])
    elif transition == "source_reassigned":
        other = _item(db_session)
        command_context["item"].feed_id = other.feed_id
    else:
        metadata = dict(accepted.task_run.metadata_json)
        if transition == "snapshot_removed":
            metadata.pop(AUTHORITY_METADATA_KEY)
        else:
            binding = decrypt_json(metadata[AUTHORITY_METADATA_KEY])
            if transition == "wrong_run":
                binding["task_run_id"] = str(uuid.uuid4())
            metadata[AUTHORITY_METADATA_KEY] = (
                binding if transition == "plaintext_snapshot" else encrypt_json(binding)
            )
        accepted.task_run.metadata_json = metadata
    db_session.commit()
    with pytest.raises(AIEgressPolicyError) as failure:
        authorize_report_command_run(db_session, run_id=accepted.task_run.id, report_id=accepted.report.id)
    assert failure.value.provider_io_outcome == "not_sent"


def test_job_status_rejects_another_credential_owned_by_same_user(db_session, command_context):
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    _, other_authority, _ = _token_authority(db_session, command_context["principal"])
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_status(
            db_session, run_id=accepted.task_run.id, report_id=accepted.report.id,
            authority=other_authority,
        )


def test_completed_job_status_uses_current_read_permissions_without_generation_permissions(db_session, command_context):
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    accepted.report.status = accepted.task_run.status = "ready"
    accepted.task_run.finished_at = datetime.now(timezone.utc)
    token = command_context["token"]
    token.scopes = ["read:reports"]
    db_session.commit()
    authorization = authorization_context_for_user(
        db_session, command_context["principal"], credential_scopes=token.scopes,
    )
    access = data_access_context_for_authorization(db_session, authorization)
    read_authority = capture_report_command_authority(
        db_session, authorization=authorization, data_access=access,
        credential_kind="api_token", credential_id=token.id,
        required_permissions=("read:reports",),
    )
    report, run = authorize_report_command_status(
        db_session, run_id=accepted.task_run.id, report_id=accepted.report.id,
        authority=read_authority,
    )
    assert report.id == accepted.report.id
    assert run.status == "ready"


def test_rest_retry_rebinds_fresh_credential_and_retains_draft_restrictions(
    client, db_session, auth_headers, command_context, monkeypatch,
):
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    old_run_id = accepted.task_run.id
    accepted.report.status = accepted.task_run.status = "error"
    accepted.task_run.finished_at = datetime.now(timezone.utc)
    command_context["token"].revoked_at = datetime.now(timezone.utc)
    db_session.commit()
    monkeypatch.setattr(report_routes, "enqueue_report_task", lambda **_kwargs: "retry-dispatch")
    headers = {**auth_headers["analyst"], "Idempotency-Key": "fresh-report-retry"}
    response = client.post(f"/reports/{accepted.report.id}/retry", headers=headers)
    assert response.status_code == 202, response.text
    retry_run = db_session.get(AITaskRun, uuid.UUID(response.json()["task_run_id"]))
    assert retry_run.id != old_run_id
    binding = decrypt_json(retry_run.metadata_json[AUTHORITY_METADATA_KEY])
    assert binding["authority"]["credential"]["credential_id"] != str(command_context["token"].id)
    assert binding["force_review"] is True
    assert binding["no_delivery"] is True
    assert accepted.report.review_required is True
    assert accepted.report.delivery_requested is False
    authorize_report_command_run(db_session, run_id=retry_run.id, report_id=accepted.report.id)
    replay = client.post(f"/reports/{accepted.report.id}/retry", headers=headers)
    assert replay.status_code == 202, replay.text
    assert replay.json()["task_run_id"] == str(retry_run.id)


def test_rest_bound_retry_requires_owner_and_idempotency(
    client, db_session, auth_headers, command_context,
):
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True)
    accepted.report.status = accepted.task_run.status = "error"
    accepted.task_run.finished_at = datetime.now(timezone.utc)
    db_session.commit()
    missing_key = client.post(f"/reports/{accepted.report.id}/retry", headers=auth_headers["analyst"])
    assert missing_key.status_code == 400
    other_owner = client.post(
        f"/reports/{accepted.report.id}/retry",
        headers={**auth_headers["admin"], "Idempotency-Key": "admin-report-retry"},
    )
    assert other_owner.status_code == 403
    assert db_session.scalar(select(func.count()).select_from(AITaskRun)) == 1


def test_internal_source_selection_is_applied_before_planning(db_session, command_context):
    unrelated = _item(db_session, text="A different source must never enter this report.")
    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True,
                      selected_item_ids=[command_context["item"].id])
    selected = list(db_session.scalars(select(ReportSourceItem.item_id).where(
        ReportSourceItem.report_id == accepted.report.id)))
    assert selected == [command_context["item"].id]
    assert unrelated.id not in selected
    with pytest.raises(HTTPException) as error:
        _queue(db_session, command_context, force_review=True, no_delivery=True,
               selected_item_ids=[unrelated.id])
    assert error.value.status_code == 409


def test_source_selection_and_acceptance_callback_commit_together(db_session, command_context):
    called = []

    def attach(report, task):
        called.append((report.id, task.id))
        command_context["principal"].email = "atomic-command@example.test"

    accepted = _queue(db_session, command_context, force_review=True, no_delivery=True,
        selected_item_ids=[command_context["item"].id], before_commit=attach)
    assert called == [(accepted.report.id, accepted.task_run.id)]
    replay = _queue(db_session, command_context, force_review=True, no_delivery=True,
        selected_item_ids=[command_context["item"].id], before_commit=attach)
    assert not replay.created
    assert len(called) == 1
    db_session.refresh(command_context["principal"])
    assert command_context["principal"].email == "atomic-command@example.test"
