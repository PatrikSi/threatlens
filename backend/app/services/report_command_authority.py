"""Credential-bound authority for durable research and report draft commands.

Snapshots contain credential identifiers and permission ceilings, never bearer
secrets. Callers must retain the returned authorization locks through disclosure.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import uuid

from starlette.exceptions import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.ai_task_run import AITaskRun
from app.models.api_token import ApiToken
from app.models.mcp_oauth import MCPDelegation, MCPOAuthClient
from app.models.report import Report
from app.models.report_source_item import ReportSourceItem
from app.services.authorization import AuthorizationContext, AuthorizationStateUnavailable
from app.services.data_access_envelopes import (
    DATA_ACCESS_RESOURCE_REPORT,
    require_data_access_for_egress,
)
from app.services.data_access_policy import DataAccessContext, DataPolicyError
from app.services.export_job_access import (
    ExportJobAccessDenied,
    assert_export_sources_visible,
    authorize_export_job,
    export_source_snapshot,
    fence_export_authorization,
)
from app.services.export_job_contracts import ExportAuthorizationSnapshot
from app.services.secret_storage import decrypt_json, encrypt_json, is_encrypted_json


AUTHORITY_METADATA_KEY = "report_command_authority"
AUTHORITY_REQUIRED_KEY = "report_command_authority_required"
REPORT_COMMAND_POLICY_KEY = "report_command_policy"


class ReportCommandAuthorityError(ExportJobAccessDenied):
    """The initiating authority no longer permits durable command execution."""


class ReportCommandLabelCap(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    enforced: bool
    allowed_label_ids: frozenset[uuid.UUID]


class ReportCommandDelegation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    client_id: uuid.UUID
    resource: str = Field(min_length=1, max_length=2048)
    label_cap: ReportCommandLabelCap


class ReportCommandAuthority(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    principal_type: Literal["user"] = "user"
    principal_id: uuid.UUID
    credential: ExportAuthorizationSnapshot
    required_permissions: tuple[str, ...] = Field(min_length=1, max_length=32)
    delegation: ReportCommandDelegation | None = None


class _ReportCommandExecution(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    task_run_id: uuid.UUID
    report_id: uuid.UUID
    authority: ReportCommandAuthority
    force_review: bool
    no_delivery: bool
    sources: tuple[tuple[uuid.UUID, uuid.UUID, uuid.UUID], ...]


@dataclass(frozen=True)
class _CredentialBoundCommand:
    principal_id: uuid.UUID
    principal_type: str = "user"
    authorization_encrypted: dict | None = None
    source_encrypted: dict | None = None


def capture_report_command_authority(
    db: Session,
    *,
    authorization: AuthorizationContext,
    data_access: DataAccessContext,
    credential_kind: str,
    credential_id: uuid.UUID,
    required_permissions: tuple[str, ...] = ("write:reports",),
) -> ReportCommandAuthority:
    """Capture a trusted HTTP/MCP context without manufacturing a Request."""
    if (
        authorization.principal_type != "user"
        or data_access.principal_type != "user"
        or authorization.principal_id != data_access.principal_id
        or not required_permissions
        or any(not authorization.has(permission) for permission in required_permissions)
    ):
        raise ReportCommandAuthorityError("The initiating authority is unavailable.")
    try:
        snapshot = ExportAuthorizationSnapshot(
            credential_kind=credential_kind,
            credential_id=credential_id,
            permissions=authorization.permissions,
            enforced=data_access.enforced,
            allowed_label_ids=data_access.allowed_label_ids,
        )
    except ValidationError as exc:
        raise ReportCommandAuthorityError("The initiating credential is unavailable.") from exc
    if snapshot.credential_kind == "service_account_token":
        raise ReportCommandAuthorityError("This command requires a human credential.")
    delegation = (
        _current_delegation(db, credential_id=credential_id)
        if credential_kind == "api_token" else None
    )
    authority = ReportCommandAuthority(
        principal_id=authorization.principal_id,
        credential=snapshot,
        required_permissions=tuple(sorted(set(required_permissions))),
        delegation=delegation,
    )
    # This verifies current credential ownership/expiry, the grant and its client,
    # and preserves the consent cap even if the caller supplied uncapped access.
    current_authorization, current_access = authorize_report_command_authority(
        db, authority=authority,
    )
    if (
        current_authorization.policy_revision != authorization.policy_revision
        or current_access.policy_revision != data_access.policy_revision
    ):
        raise ReportCommandAuthorityError("The initiating authority changed.")
    return authority


def authorize_report_command_authority(
    db: Session,
    *,
    authority: ReportCommandAuthority,
    required_permissions: tuple[str, ...] = (),
) -> tuple[AuthorizationContext, DataAccessContext]:
    """Rebuild current authority under its original credential and label ceiling.

    Lock order matches durable exports: IAM, data policy, owner, credential, then
    optional MCP client. The caller owns the transaction and must not commit
    between this check and the operation it authorizes.
    """
    permissions = tuple(sorted(set(authority.required_permissions + required_permissions)))
    settings = get_settings()
    if {"read:mcp", "write:mcp"}.intersection(permissions) and not settings.mcp_enabled:
        raise ReportCommandAuthorityError("The initiating command channel is disabled.")
    if "write:mcp" in permissions and not settings.mcp_report_commands_enabled:
        raise ReportCommandAuthorityError("The initiating command channel is disabled.")
    boundary = _CredentialBoundCommand(authority.principal_id)
    try:
        authorization, access = authorize_export_job(
            db, boundary, snapshot=authority.credential,
            required_permissions=permissions,
        )
        fence_export_authorization(
            db, boundary, authorization, access,
            snapshot=authority.credential, required_permissions=permissions,
        )
        current = (
            _current_delegation(db, credential_id=authority.credential.credential_id, lock=True)
            if authority.credential.credential_kind == "api_token" else None
        )
        if current != authority.delegation:
            raise ReportCommandAuthorityError("The initiating delegation changed.")
        if current is not None:
            from app.services.mcp_oauth import cap_delegated_access, oauth_urls

            _, resource = oauth_urls()
            if current.resource != resource:
                raise ReportCommandAuthorityError("The initiating delegation changed.")
            access = cap_delegated_access(access, current.label_cap.model_dump(mode="json"))
        if authority.credential.credential_kind == "api_token":
            credential = db.get(ApiToken, authority.credential.credential_id)
            for permission in ("read:mcp", "write:mcp"):
                if permission in permissions and permission not in (credential.scopes if credential else ()):
                    raise ReportCommandAuthorityError("The initiating credential no longer opts in to this command.")
        return authorization, access
    except ExportJobAccessDenied:
        raise
    except (ValueError, KeyError, TypeError, DataPolicyError, AuthorizationStateUnavailable, HTTPException) as exc:
        raise ReportCommandAuthorityError("The initiating authority is unavailable.") from exc


def _current_delegation(
    db: Session, *, credential_id: uuid.UUID, lock: bool = False,
) -> ReportCommandDelegation | None:
    credential = db.get(ApiToken, credential_id)
    statement = select(MCPDelegation).where(MCPDelegation.token_id == credential_id)
    if lock:
        statement = statement.with_for_update(read=True)
    delegation = db.scalar(statement.execution_options(populate_existing=True))
    delegated_token = credential is not None and credential.token_prefix.startswith("tlmcp_")
    if delegation is None:
        if delegated_token:
            raise ReportCommandAuthorityError("The initiating delegation is unavailable.")
        return None
    if not delegated_token:
        raise ReportCommandAuthorityError("The initiating credential family changed.")
    statement = select(MCPOAuthClient).where(MCPOAuthClient.id == delegation.client_id)
    if lock:
        statement = statement.with_for_update(read=True)
    client = db.scalar(statement.execution_options(populate_existing=True))
    if client is None or client.revoked_at is not None:
        raise ReportCommandAuthorityError("The initiating delegation was revoked.")
    try:
        return ReportCommandDelegation(
            client_id=delegation.client_id, resource=delegation.resource,
            label_cap=ReportCommandLabelCap.model_validate(delegation.label_cap_json),
        )
    except ValidationError as exc:
        raise ReportCommandAuthorityError("The initiating delegation is unavailable.") from exc


def attach_report_command_authority(
    db: Session,
    *,
    run: AITaskRun,
    report: Report,
    authority: ReportCommandAuthority,
    force_review: bool = False,
    no_delivery: bool = False,
) -> None:
    """Seal task/resource binding and original source membership with authority."""
    if run.report_id != report.id or report.owner_user_id != authority.principal_id:
        raise ReportCommandAuthorityError("The command resource owner does not match.")
    if AUTHORITY_METADATA_KEY in (run.metadata_json or {}):
        raise ReportCommandAuthorityError("The command authority is immutable.")
    item_ids = _report_source_ids(db, report.id)
    sources = export_source_snapshot(db, item_ids)
    _, access = authorize_report_command_authority(
        db, authority=authority, required_permissions=("write:reports",),
    )
    assert_export_sources_visible(
        db, _CredentialBoundCommand(authority.principal_id, source_encrypted=sources), access,
    )
    require_data_access_for_egress(
        db, resource_type=DATA_ACCESS_RESOURCE_REPORT, resource_id=report.id, context=access,
    )
    execution = _ReportCommandExecution(
        task_run_id=run.id, report_id=report.id, authority=authority,
        force_review=force_review, no_delivery=no_delivery, sources=sources,
    )
    run.metadata_json = {
        **(run.metadata_json or {}),
        AUTHORITY_REQUIRED_KEY: True,
        AUTHORITY_METADATA_KEY: encrypt_json(execution.model_dump(mode="json")),
    }
    report.generation_context_json = {
        **(report.generation_context_json or {}),
        REPORT_COMMAND_POLICY_KEY: {
            "authority_required": True, "force_review": force_review,
            "no_delivery": no_delivery,
        },
    }
    db.add(run)
    db.add(report)


def authorize_report_command_run(
    db: Session, *, run_id: uuid.UUID, report_id: uuid.UUID,
) -> None:
    """Provider callback; legacy ordinary reports retain their existing policy."""
    from app.services.ai_egress_data_policy import AIEgressPolicyError

    try:
        run = db.get(AITaskRun, run_id)
        report = db.get(Report, report_id)
        if run is None or report is None or run.report_id != report.id or run.task_type != "report":
            raise ReportCommandAuthorityError("The command resource is unavailable.")
        metadata = run.metadata_json or {}
        policy = (report.generation_context_json or {}).get(REPORT_COMMAND_POLICY_KEY, {})
        required = metadata.get(AUTHORITY_REQUIRED_KEY) or policy.get("authority_required")
        sealed = metadata.get(AUTHORITY_METADATA_KEY)
        if not required and sealed is None:
            return
        if not required or not is_encrypted_json(sealed):
            raise ReportCommandAuthorityError("The initiating authority is unavailable.")
        execution = _ReportCommandExecution.model_validate(decrypt_json(sealed))
        if (
            execution.task_run_id != run.id or execution.report_id != report.id
            or execution.authority.principal_id != report.owner_user_id
            or run.actor_user_id != report.owner_user_id
            or run.status not in {"queued", "running"} or run.finished_at is not None
            or metadata.get("cancel_requested_at")
            or policy != {
                "authority_required": True, "force_review": execution.force_review,
                "no_delivery": execution.no_delivery,
            }
        ):
            raise ReportCommandAuthorityError("The command execution binding changed.")
        _, access = authorize_report_command_authority(
            db, authority=execution.authority, required_permissions=("write:reports",),
        )
        if execution.force_review and not report.review_required:
            raise ReportCommandAuthorityError("The command review policy changed.")
        if execution.no_delivery and report.delivery_requested:
            raise ReportCommandAuthorityError("The command delivery policy changed.")
        expected = sorted(source[0] for source in execution.sources)
        if _report_source_ids(db, report.id) != expected:
            raise ReportCommandAuthorityError("The command source membership changed.")
        boundary = _CredentialBoundCommand(
            execution.authority.principal_id,
            source_encrypted=[[str(value) for value in source] for source in execution.sources],
        )
        assert_export_sources_visible(db, boundary, access)
        require_data_access_for_egress(
            db, resource_type=DATA_ACCESS_RESOURCE_REPORT,
            resource_id=report.id, context=access,
        )
    except (ExportJobAccessDenied, ValueError, TypeError, KeyError, DataPolicyError, AuthorizationStateUnavailable, HTTPException) as exc:
        raise AIEgressPolicyError(
            "The initiating credential, source access or draft policy no longer permits this command.",
            retryable=False,
        ) from exc


def authorize_report_command_status(
    db: Session,
    *,
    run_id: uuid.UUID,
    report_id: uuid.UUID,
    authority: ReportCommandAuthority,
) -> tuple[Report, AITaskRun]:
    """Read a sealed job only through the same initiating credential/delegation.

    Polling requires current read authority; completed jobs do not require the
    caller to retain generation permissions. The accepting read/label ceilings
    still constrain the result.
    """
    try:
        run = db.get(AITaskRun, run_id)
        report = db.get(Report, report_id)
        if run is None or report is None or run.task_type != "report" or run.report_id != report.id:
            raise ReportCommandAuthorityError("The command is unavailable.")
        metadata = run.metadata_json or {}
        sealed = metadata.get(AUTHORITY_METADATA_KEY)
        if not metadata.get(AUTHORITY_REQUIRED_KEY) or not is_encrypted_json(sealed):
            raise ReportCommandAuthorityError("The command is unavailable.")
        execution = _ReportCommandExecution.model_validate(decrypt_json(sealed))
        original = execution.authority
        if (
            execution.task_run_id != run.id or execution.report_id != report.id
            or original.principal_id != authority.principal_id
            or original.principal_id != report.owner_user_id
            or run.actor_user_id != report.owner_user_id
            or original.credential.credential_id != authority.credential.credential_id
            or original.credential.credential_kind != authority.credential.credential_kind
            or original.delegation != authority.delegation
        ):
            raise ReportCommandAuthorityError("The command is unavailable.")
        authorize_report_command_authority(
            db, authority=authority, required_permissions=("read:reports",),
        )
        read_authority = original.model_copy(update={
            "required_permissions": ("read:reports",),
        })
        _, access = authorize_report_command_authority(db, authority=read_authority)
        if _report_source_ids(db, report.id) != sorted(source[0] for source in execution.sources):
            raise ReportCommandAuthorityError("The command is unavailable.")
        boundary = _CredentialBoundCommand(
            original.principal_id,
            source_encrypted=[[str(value) for value in source] for source in execution.sources],
        )
        assert_export_sources_visible(db, boundary, access)
        require_data_access_for_egress(
            db, resource_type=DATA_ACCESS_RESOURCE_REPORT,
            resource_id=report.id, context=access,
        )
        return report, run
    except ExportJobAccessDenied:
        raise
    except (ValueError, KeyError, TypeError, DataPolicyError, AuthorizationStateUnavailable, HTTPException) as exc:
        raise ReportCommandAuthorityError("The command is unavailable.") from exc


def _report_source_ids(db: Session, report_id: uuid.UUID) -> list[uuid.UUID]:
    item_ids = list(db.scalars(
        select(ReportSourceItem.item_id).where(ReportSourceItem.report_id == report_id)
    ).all())
    if not item_ids or any(value is None for value in item_ids):
        raise ReportCommandAuthorityError("The command source membership is unavailable.")
    return sorted(item_ids)
