"""Current actor and evidence fences shared by research API, tools and workers."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.api_errors import ApiHTTPException
from app.models.research import ResearchRun, ResearchSession
from app.models.user import User
from app.services.authorization import AuthorizationContext, fence_authorization_context
from app.services.data_access_policy import DataAccessContext, fence_data_access_context
from app.services.export_job_access import (
    ExportJobAccessDenied,
    assert_export_sources_visible,
    load_export_sources,
)
from app.services.mcp_read_contracts import MCPReadContext
from app.services.report_command_authority import (
    ReportCommandAuthority,
    authorize_report_command_authority,
    capture_report_command_authority,
)
from app.services.secret_storage import (
    decrypt_json,
    encrypt_json,
    is_encrypted_json,
    keyed_hexdigest,
)

RESEARCH_READ = "read:research"
RESEARCH_WRITE = "write:research"
EXECUTION_PERMISSIONS = (RESEARCH_READ, RESEARCH_WRITE, "read:items")
TERMINAL_RESEARCH = frozenset({"ready", "error", "blocked", "canceled"})


def fail(code: str, message: str, status: int = 409):
    raise ApiHTTPException(status_code=status, detail=message, error_code=code)


def utcnow():
    return datetime.now(timezone.utc)


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode()
    ).hexdigest()


def request_identity(key: str | None, *, operation: str) -> str:
    if (
        not key
        or not 8 <= len(key) <= 128
        or any(ord(char) < 33 or ord(char) > 126 for char in key)
    ):
        fail(
            "idempotency_key_required",
            "Supply a stable 8–128 character Idempotency-Key for this operation.",
            422,
        )
    return digest([operation, key])


def capture_authority(
    db: Session,
    request: Request,
    authorization: AuthorizationContext,
    access: DataAccessContext,
    *,
    baseline_report=False,
    required_permissions=EXECUTION_PERMISSIONS,
):
    kind = getattr(request.state, "auth_credential_kind", None)
    credential_id = {
        "session_cookie": getattr(request.state, "auth_session_id", None),
        "api_token": getattr(request.state, "api_token_id", None),
    }.get(kind)
    if credential_id is None or authorization.principal_type != "user":
        fail(
            "research_credential_required",
            "Research requires a current personal session or API credential.",
            403,
        )
    return capture_report_command_authority(
        db,
        authorization=authorization,
        data_access=access,
        credential_kind=kind,
        credential_id=credential_id,
        required_permissions=(
            *required_permissions,
            *(("read:reports",) if baseline_report else ()),
        ),
    )


def authority_for_run(run: ResearchRun) -> ReportCommandAuthority:
    try:
        return ReportCommandAuthority.model_validate(
            decrypt_research_state(run.authorization_encrypted)
        )
    except ValueError as exc:
        raise ApiHTTPException(
            status_code=503,
            error_code="research_payload_unavailable",
            detail="Stored research authority is unavailable.",
        ) from exc


def decrypt_research_state(value):
    if not is_encrypted_json(value):
        fail(
            "research_payload_unavailable",
            "Stored research cannot be read safely.",
            503,
        )
    try:
        return decrypt_json(value)
    except (ValueError, TypeError) as exc:
        raise ApiHTTPException(
            status_code=503,
            error_code="research_payload_unavailable",
            detail="Stored research cannot be read safely.",
        ) from exc


def payload_for_run(run: ResearchRun) -> dict:
    value = decrypt_research_state(run.payload_encrypted)
    if not isinstance(value, dict):
        fail(
            "research_payload_unavailable",
            "Stored research cannot be read safely.",
            503,
        )
    return value


def save_payload(run: ResearchRun, payload: dict):
    # No model or remote result may grow durable conversation state without bound.
    if (
        len(json.dumps(payload, ensure_ascii=True, allow_nan=False).encode())
        > 1_048_576
    ):
        fail("research_storage_limit", "Research exceeded its retained evidence limit.")
    run.payload_encrypted = encrypt_json(payload)
    run.updated_at = utcnow()


def owner_session(
    db: Session, session_id: uuid.UUID, user_id: uuid.UUID, *, lock=False
):
    statement = select(ResearchSession).where(
        ResearchSession.id == session_id, ResearchSession.owner_user_id == user_id
    )
    if lock:
        statement = statement.with_for_update()
    result = db.scalar(statement.execution_options(populate_existing=True))
    if result is None:
        fail("research_not_found", "Research is unavailable.", 404)
    return result


def owner_run(db: Session, run_id: uuid.UUID, user_id: uuid.UUID, *, lock=False):
    statement = (
        select(ResearchRun)
        .join(ResearchSession, ResearchRun.session_id == ResearchSession.id)
        .where(
            ResearchRun.id == run_id,
            ResearchRun.owner_user_id == user_id,
            ResearchSession.owner_user_id == user_id,
        )
    )
    if lock:
        statement = statement.with_for_update(of=ResearchRun)
    result = db.scalar(statement.execution_options(populate_existing=True))
    if result is None:
        fail("research_not_found", "Research is unavailable.", 404)
    return result


def assert_evidence_access(
    db: Session,
    run: ResearchRun,
    access: DataAccessContext,
    *,
    authorization: AuthorizationContext | None = None,
):
    payload = payload_for_run(run)
    decrypt_research_state(run.source_encrypted)
    try:
        captured = load_export_sources(run)
        if {str(source.item_id) for source in captured} != {
            source["item_id"] for source in payload.get("sources", [])
        }:
            fail(
                "research_payload_unavailable",
                "Stored research evidence scope is unavailable.",
                503,
            )
        assert_export_sources_visible(db, run, access)
    except ExportJobAccessDenied as exc:
        raise ApiHTTPException(
            status_code=403,
            detail="A research source is no longer accessible.",
            error_code="research_evidence_unavailable",
        ) from exc
    if payload.get("report_references") and (
        authorization is None or not authorization.has("read:reports")
    ):
        fail(
            "research_evidence_unavailable",
            "Current report access is required to read this research.",
            403,
        )
    from app.models.research import ResearchConnector
    for grant in payload.get("tool_grants", {}).values():
        try:
            captured_label = uuid.UUID(grant["result_handling_label_id"])
            connector_id = uuid.UUID(grant["connector_id"])
        except (ValueError, KeyError, TypeError):
            fail("research_payload_unavailable", "Stored external evidence provenance is unavailable.", 503)
        current_label = db.scalar(select(ResearchConnector.result_handling_label_id).where(ResearchConnector.id == connector_id).with_for_update(read=True))
        if current_label is None or not access.allows(captured_label) or not access.allows(current_label):
            fail("research_evidence_unavailable", "External research evidence handling access changed.", 403)
    for reference in payload.get("report_references", []):
        report = authorized_baseline_report(
            db, report_id=uuid.UUID(reference["id"]), access=access
        )
        if report.editorial_version != reference["editorial_version"]:
            fail(
                "research_source_changed",
                "A baseline report changed; start a fresh research run.",
            )


def authorized_baseline_report(
    db: Session, *, report_id: uuid.UUID, access: DataAccessContext
):
    from types import SimpleNamespace
    from app.models.report import Report
    from app.services.report_read_access import get_accessible_report
    from app.services.data_access_envelopes import DATA_ACCESS_RESOURCE_REPORT
    from app.services.mcp_read_service import _bounded_egress
    from app.services.mcp_read_contracts import MCPReadError

    report = get_accessible_report(
        db,
        report_id=report_id,
        data_access=access,
        read_lock=True,
        load_fields=(Report.id, Report.editorial_version),
    )
    if report is None:
        fail(
            "research_evidence_unavailable",
            "A research source is no longer accessible.",
            403,
        )
    # Native baseline consumption shares MCP's bounded envelope/current-feed
    # fence, including legacy label mismatches; no separate weaker read policy.
    try:
        _bounded_egress(
            db,
            SimpleNamespace(data_access=access),
            DATA_ACCESS_RESOURCE_REPORT,
            report.id,
        )
    except MCPReadError:
        fail(
            "research_evidence_unavailable",
            "The baseline report is inaccessible or exceeds bounded provenance limits.",
            403,
        )
    return report


def current_run_context(
    db: Session, run: ResearchRun, *, executing=False
) -> MCPReadContext:
    authority = authority_for_run(run)
    authorization, access = authorize_report_command_authority(
        db, authority=authority, required_permissions=EXECUTION_PERMISSIONS
    )
    if run.owner_user_id != authority.principal_id:
        fail(
            "research_authority_invalid",
            "Research authority does not match its owner.",
            403,
        )
    if executing:
        db.refresh(run)
        if run.cancel_requested or run.status in TERMINAL_RESEARCH:
            fail("research_stopped", "Research was canceled or already settled.")
        if run.deadline_at and run.deadline_at <= utcnow():
            fail(
                "research_deadline_exceeded",
                "Research reached its accepted elapsed-time limit.",
            )
    assert_evidence_access(db, run, access, authorization=authorization)
    user = db.get(User, run.owner_user_id)
    if user is None:
        fail("research_not_found", "Research is unavailable.", 404)
    return read_context(user, authorization, access, authority)


def read_context(user, authorization, access, authority):
    return MCPReadContext(
        principal=user,
        authorization=authorization,
        data_access=access,
        credential_snapshot=authority.credential,
        cursor_secret=bytes.fromhex(
            keyed_hexdigest(str(user.id), purpose="research-cursor")
        ),
    )


def fence_request(
    db: Session, authorization: AuthorizationContext, access: DataAccessContext
):
    fence_authorization_context(db, authorization)
    fence_data_access_context(db, access)
