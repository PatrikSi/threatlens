"""Stateless MCP reads and separately enabled, scoped report commands."""
from __future__ import annotations

import hashlib
import logging
import time
from contextlib import ExitStack
from typing import Literal

from fastapi import APIRouter, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse, Response

from app.api.deps import resolve_client_ip
from app.api.mcp_context import parse_mcp_bearer_token, resolve_mcp_read_context
from app.core.config import get_settings
from app.core.api_errors import ApiHTTPException
from app.core.token_scopes import SCOPE_READ_MCP
from app.db import session as db_session
from app.db.budgets import DatabaseDeadlineExceeded
from app.services.data_access_policy import DataPolicyError
from app.services.export_job_access import ExportJobAccessDenied
from app.services.mcp_access import (
    fence_mcp_read_context, mcp_transfer_timeout_seconds, record_mcp_audit,
)
from app.services.mcp_dispatch import dispatch_mcp_read, dispatch_mcp_command, mcp_audit_operation, mcp_tool_required_permissions
from app.services.mcp_commands import COMMAND_ARGUMENTS, authorize_mcp_command_context
from app.services.mcp_challenges import bearer_challenge
from app.services.mcp_protocol import MCPProtocolError, MCPRequest, error_response, parse_json, parse_request
from app.services.mcp_read_contracts import MCPReadContext, json_bytes
from app.services.mcp_runtime import database_failure_code, enforce_mcp_rate_limit, mcp_database_budget, remaining_seconds
from app.services.mcp_transport import MCPBodyTooLarge, transport_error

router = APIRouter(tags=["MCP"])
logger = logging.getLogger("threatlens.mcp")


@router.post(
    "/mcp", response_class=Response,
    summary="MCP endpoint using explicit read and optional report-command consent",
    description=(
        "Stateless MCP Streamable HTTP supporting protocol revisions 2026-07-28 and 2025-11-25. "
        "Requires MCP_ENABLED and a personal or service-account bearer token explicitly containing read:mcp. "
        "Each tool also requires its ordinary resource permissions. Cookie sessions are not supported; OAuth discovery and delegated access require MCP_OAUTH_ENABLED. "
        "Report draft commands additionally require MCP_REPORT_COMMANDS_ENABLED, a human credential and literal write:mcp scope; acceptance is idempotent and forces editorial review without delivery. "
        "Requests and responses use MCP JSON-RPC envelopes, rather than the REST error contract."
    ),
    openapi_extra={
        "security": [{"ApiTokenBearer": []}],
        "x-threatlens-error-format": "mcp-jsonrpc",
        "x-threatlens-required-token-scopes": [SCOPE_READ_MCP],
        "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}},
        "responses": {"200": {"description": "MCP JSON-RPC result or tool error", "content": {"application/json": {"schema": {"type": "object"}}}},
                      "202": {"description": "Legacy initialized notification accepted"},
                      **{str(code): {"description": "MCP JSON-RPC protocol, authorization or transport error", "content": {"application/json": {"schema": {"type": "object"}}}}
                         for code in (400, 401, 403, 404, 405, 406, 413, 415, 429, 500, 503, 504)}},
    },
)
async def handle_mcp_request(request: Request) -> Response:
    try:
        body = await request.body()
        rpc = parse_request(parse_json(body), request.headers)
    except MCPBodyTooLarge:
        return transport_error(413, "mcp_request_too_large", "MCP request exceeds the configured byte limit.")
    except ClientDisconnect:
        return Response(status_code=499)
    except MCPProtocolError as exc:
        return JSONResponse(error_response(exc), status_code=exc.status_code, headers={"Cache-Control": "no-store"})
    # The outer MCP middleware owns cleanup through the final socket send. A
    # response/background callback would release fences too early behind the
    # application's ordinary HTTP logging middleware.
    resources = ExitStack()
    request.scope.setdefault("state", {})["mcp_cleanup"] = resources.close
    return await run_in_threadpool(_prepare_response, request, rpc, resources)


# Authentication runs inside the owned transaction so MCP can retain its fences
# through transfer. Publish the same permission metadata used by dependency gates.
handle_mcp_request._threatlens_required_scopes = (SCOPE_READ_MCP,)


def _prepare_response(request: Request, rpc: MCPRequest, resources: ExitStack) -> Response:
    settings = get_settings()
    deadline = request.state.mcp_deadline
    context: MCPReadContext | None = None
    db: Session | None = None
    audit_db: Session | None = None
    operation = mcp_audit_operation(rpc)
    try:
        enforce_mcp_rate_limit(bucket=f"source:{resolve_client_ip(request)}",
                               limit=settings.mcp_rate_limit_per_minute * 5, deadline=deadline)
        token = parse_mcp_bearer_token(request)
        # Acquire both connections before taking any policy/credential locks.
        # Pin them across credential-use commits so auditing cannot wait on an
        # exhausted pool while the response holds authorization fences.
        read_connection = resources.enter_context(db_session.engine.connect())
        remaining_seconds(deadline)
        audit_connection = resources.enter_context(db_session.engine.connect())
        remaining_seconds(deadline)
        db = resources.enter_context(Session(bind=read_connection, autoflush=False))
        audit_db = resources.enter_context(Session(bind=audit_connection, autoflush=False))
        with mcp_database_budget(db, deadline=deadline):
            context = resolve_mcp_read_context(
                request, db,
                cursor_secret=hashlib.sha256(("threatlens-mcp-cursors-v1:" + settings.jwt_secret).encode()).digest(),
            )
            enforce_mcp_rate_limit(
                bucket=f"principal:{context.authorization.principal_type}:{context.principal.id}",
                limit=settings.mcp_rate_limit_per_minute, deadline=deadline,
            )
            if token.startswith("tlmcp_"):
                _require_delegated_tool_scopes(context, rpc)
            command = rpc.method == "tools/call" and operation in COMMAND_ARGUMENTS
            dispatcher = dispatch_mcp_command if command else dispatch_mcp_read
            payload, failed = dispatcher(
                db, context=context, request=rpc,
                response_limit=settings.mcp_response_max_bytes,
                canonical_base_url=settings.public_app_url or "",
            )
            if command:
                # Acceptance commits durably. End its post-commit locks and build
                # an entirely fresh context; never reuse an ended read fence.
                db.rollback()
                context = resolve_mcp_read_context(
                    request, db,
                    cursor_secret=hashlib.sha256(("threatlens-mcp-cursors-v1:" + settings.jwt_secret).encode()).digest(),
                )
            encoded = json_bytes(payload) if payload is not None else b""
            if len(encoded) > settings.mcp_response_max_bytes:
                raise MCPProtocolError(-32603, "Response exceeds the configured byte limit.", status_code=503, request_id=rpc.request_id)
            permissions = mcp_tool_required_permissions(operation) if rpc.method == "tools/call" and not failed else ()
            fence_mcp_read_context(db, context, required_permissions=permissions)
            if command and not failed:
                authorize_mcp_command_context(db, context, operation)
            _audit(request, audit_db, context, operation, "denied" if failed else "prepared", deadline)
            # Auditing commits only its separate session. Recheck that no domain
            # helper ended this read's authorization transaction before delivery.
            fence_mcp_read_context(db, context, required_permissions=permissions)
            if command and not failed:
                authorize_mcp_command_context(db, context, operation)
            allowance = mcp_transfer_timeout_seconds(db, context, maximum=remaining_seconds(deadline))
            request.state.mcp_deadline = min(deadline, time.monotonic() + allowance)
        logger.info("mcp_request_prepared operation=%s outcome=%s", operation, "denied" if failed else "prepared")
        return Response(
            encoded, status_code=202 if payload is None else 200,
            media_type="application/json" if payload is not None else None,
            headers={"Cache-Control": "no-store", "MCP-Protocol-Version": rpc.protocol_version},
        )
    except Exception as exc:
        # Do not hold failed policy/resource locks while persisting diagnostics.
        if db is not None:
            _rollback_failed_read(db)
        if audit_db is not None:
            _audit_failure(request, audit_db, context, operation, deadline)
        return _error_response(rpc, exc)


def _rollback_failed_read(db: Session) -> None:
    """Cleanup is best effort and must not replace the original MCP error."""
    try:
        db.rollback()
    except Exception as exc:
        logger.warning("mcp_rollback_failed error_type=%s", type(exc).__name__)
        try:
            db.invalidate()
        except Exception as invalidate_error:
            logger.warning("mcp_invalidation_failed error_type=%s", type(invalidate_error).__name__)


def _audit(
    request: Request, audit_db: Session, context: MCPReadContext | None,
    operation: str, outcome: Literal["prepared", "denied", "failed"], deadline: float,
) -> None:
    with mcp_database_budget(audit_db, deadline=deadline):
        record_mcp_audit(audit_db, request, context=context, operation=operation, outcome=outcome)
        audit_db.commit()


def _audit_failure(
    request: Request, audit_db: Session, context: MCPReadContext | None,
    operation: str, deadline: float,
) -> None:
    try:
        remaining_seconds(deadline)
        audit_db.rollback()
        _audit(request, audit_db, context, operation, "failed", deadline)
    except Exception as exc:
        logger.warning("mcp_audit_unavailable error_type=%s", type(exc).__name__)


def _required_scopes(rpc: MCPRequest) -> tuple[str, ...]:
    if rpc.method != "tools/call":
        return ()
    try:
        return mcp_tool_required_permissions(rpc.params.get("name", ""))
    except (KeyError, TypeError):
        return ()


def _require_delegated_tool_scopes(context: MCPReadContext, rpc: MCPRequest) -> None:
    required = _required_scopes(rpc)
    if any(not context.authorization.has(scope) for scope in required):
        raise ApiHTTPException(
            status_code=403,
            error_code="mcp_insufficient_scope",
            detail="This operation requires additional scopes. Reauthorize your MCP client with the requested scopes.",
        )


def _error_response(rpc: MCPRequest, exc: Exception) -> Response:
    headers = {"Cache-Control": "no-store"}
    database_failure = database_failure_code(exc)
    if isinstance(exc, MCPProtocolError):
        error = exc
    elif isinstance(exc, HTTPException):
        headers.update(exc.headers or {})
        error = MCPProtocolError(-31000, str(exc.detail), status_code=exc.status_code, request_id=rpc.request_id,
                                 data={"code": getattr(exc, "error_code", "mcp_access_denied")})
    elif isinstance(exc, ExportJobAccessDenied):
        error = MCPProtocolError(-31000, "MCP access is no longer available. Reauthenticate and retry.",
                                 status_code=403, request_id=rpc.request_id, data={"code": "mcp_access_changed"})
    elif isinstance(exc, DataPolicyError):
        error = MCPProtocolError(-31000, "MCP data access could not be authorized. Check access and retry.",
                                 status_code=exc.status_code, request_id=rpc.request_id, data={"code": exc.code})
    elif isinstance(exc, (DatabaseDeadlineExceeded, TimeoutError)) or database_failure == "deadline":
        error = MCPProtocolError(-31000, "MCP request timed out. Retry with a smaller request.",
                                 status_code=504, request_id=rpc.request_id, data={"code": "mcp_deadline"})
    elif database_failure == "contention":
        error = MCPProtocolError(-31000, "MCP data is temporarily busy. Retry shortly.",
                                 status_code=503, request_id=rpc.request_id, data={"code": "mcp_database_busy"})
    else:
        logger.error("mcp_request_failed error_type=%s", type(exc).__name__)
        error = MCPProtocolError(-32603, "MCP is temporarily unavailable. Retry shortly.",
                                 status_code=503 if isinstance(exc, SQLAlchemyError) else 500,
                                 request_id=rpc.request_id, data={"code": "mcp_unavailable"})
    if error.status_code in {429, 503}:
        headers.setdefault("Retry-After", "5")
    scope_denied = error.status_code == 403 and (
        (error.data or {}).get("code") in {"mcp_scope_required", "mcp_insufficient_scope"}
        or 'error="insufficient_scope"' in headers.get("WWW-Authenticate", "")
    )
    if error.status_code == 401 or scope_denied:
        headers["WWW-Authenticate"] = bearer_challenge(
            required_scopes=_required_scopes(rpc), insufficient_scope=scope_denied
        )
    logger.warning("mcp_request_rejected error_code=%s status=%s", (error.data or {}).get("code", "mcp_protocol_error"), error.status_code)
    return JSONResponse(error_response(error), status_code=error.status_code, headers=headers)
