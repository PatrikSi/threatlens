"""MCP report commands retain separate consent, durable intent and job scope."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.ai_task_run import AITaskRun
from app.models.report import Report
from app.models.user import User
from app.services import report_commands
from app.services.ai_config import load_active_ai_settings
from app.services.data_access_retention import prune_deleted_resource_envelopes
from tests.integration.test_mcp_http import _request


@pytest.fixture
def command_env(mcp_http_environment, monkeypatch):
    env = mcp_http_environment
    monkeypatch.setenv("MCP_REPORT_COMMANDS_ENABLED", "true")
    get_settings.cache_clear()
    with Session(env.engine) as db:
        db.get(User, env.user_id).role = "analyst"
        active = replace(
            load_active_ai_settings(db, feature_type="report"),
            ai_enabled=True,
            ai_configured=True,
            reporting_enabled=True,
        )
        db.commit()
    # Only configuration is synthetic; planning, source retention, authority,
    # idempotency, task acceptance and response fences use their real services.
    monkeypatch.setattr(
        report_commands, "_active_reporting_settings", lambda _db: active
    )
    token = env.issue_token(
        ["read:mcp", "write:mcp", "read:items", "read:reports", "write:reports"]
    )
    now = datetime.now(timezone.utc)
    payload = {
        "report": {
            "title": "Reviewed MCP draft",
            "period_start": (now - timedelta(days=1)).isoformat(),
            "period_end": now.isoformat(),
            "filters": {"feed_ids": [str(env.feed_id)]},
            "sections": [{"key": "sources", "title": "Sources"}],
        },
        "idempotency_key": str(uuid.uuid4()),
    }
    yield env, token, payload
    with Session(env.engine) as db:
        reports = list(
            db.scalars(select(Report.id).where(Report.owner_user_id == env.user_id))
        )
        tasks = list(
            db.scalars(select(AITaskRun.id).where(AITaskRun.actor_user_id == env.user_id))
        )
        db.execute(delete(Report).where(Report.id.in_(reports)))
        db.execute(delete(AITaskRun).where(AITaskRun.id.in_(tasks)))
        prune_deleted_resource_envelopes(
            db,
            resources=[
                *(("report", identifier) for identifier in reports),
                *(("ai_task_run", identifier) for identifier in tasks),
            ],
        )
        db.commit()


def _call(env, token, name, args):
    return _request(env, "tools/call", name=name, token=token.value, arguments=args)


def test_command_catalogue_requires_gate_human_and_literal_write_consent(
    command_env, monkeypatch
):
    env, token, payload = command_env
    tools = _request(env, token=token.value).json()["result"]["tools"]
    commands = {
        "preview_report_generation",
        "generate_report_draft",
        "get_report_generation",
    }
    assert commands <= {tool["name"] for tool in tools}
    assert (
        next(tool for tool in tools if tool["name"] == "generate_report_draft")[
            "annotations"
        ]["readOnlyHint"]
        is False
    )
    wildcard = env.issue_token(["read:mcp", "*:*"])
    assert commands.isdisjoint(
        tool["name"]
        for tool in _request(env, token=wildcard.value).json()["result"]["tools"]
    )
    assert (
        _call(env, wildcard, "generate_report_draft", payload).json()["result"][
            "isError"
        ]
        is True
    )
    machine = env.issue_service_token()
    assert commands.isdisjoint(
        tool["name"]
        for tool in _request(env, token=machine.value).json()["result"]["tools"]
    )
    monkeypatch.setenv("MCP_REPORT_COMMANDS_ENABLED", "false")
    get_settings.cache_clear()
    assert commands.isdisjoint(
        tool["name"]
        for tool in _request(env, token=token.value).json()["result"]["tools"]
    )
    assert (
        _call(env, token, "generate_report_draft", payload).json()["result"]["isError"]
        is True
    )


def test_preview_is_read_only_and_generation_is_idempotent_reviewed_and_scoped(
    command_env,
):
    env, token, payload = command_env
    preview = _call(
        env, token, "preview_report_generation", {"report": payload["report"]}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["result"]["isError"] is False, preview.text
    assert preview.json()["result"]["structuredContent"]["data"]["total_matches"] == 1
    with Session(env.engine) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Report)
                .where(Report.owner_user_id == env.user_id)
            )
            == 0
        )
    response = _call(env, token, "generate_report_draft", payload)
    assert response.status_code == 200, response.text
    assert response.json()["result"]["isError"] is False, response.text
    data = response.json()["result"]["structuredContent"]["data"]
    assert data["created"] is True
    assert data["review_required"] is True and data["delivery_requested"] is False
    assert data["publication_status"] == "draft" and data["dispatch_pending"] is True
    replay = _call(env, token, "generate_report_draft", payload)
    assert replay.status_code == 200, replay.text
    repeated = replay.json()["result"]["structuredContent"]["data"]
    assert (
        repeated["report_id"] == data["report_id"]
        and repeated["task_run_id"] == data["task_run_id"]
    )
    assert repeated["created"] is False
    status_args = {key: data[key] for key in ("report_id", "task_run_id")}
    status = _call(env, token, "get_report_generation", status_args)
    assert status.status_code == 200 and status.json()["result"]["isError"] is False, (
        status.text
    )
    other = env.issue_token(["read:mcp", "write:mcp", "read:reports"])
    denied = _call(env, other, "get_report_generation", status_args)
    assert denied.status_code == 403, denied.text
    changed = _call(
        env,
        token,
        "generate_report_draft",
        payload | {"report": payload["report"] | {"title": "Changed intent"}},
    )
    assert changed.status_code == 200 and changed.json()["result"]["isError"] is True, (
        changed.text
    )
    with Session(env.engine) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(Report)
                .where(Report.owner_user_id == env.user_id)
            )
            == 1
        )
        run = db.get(AITaskRun, uuid.UUID(data["task_run_id"]))
        assert run.metadata_json["report_command_authority_required"] is True
        assert run.dispatch_next_attempt_at is not None


@pytest.mark.parametrize(
    "change",
    [
        {"idempotency_key": None},
        {"idempotency_key": ""},
        {"report": {"deliver_when_ready": True}},
        {"report": {"period_start": "2026-01-01"}},
    ],
)
def test_commands_reject_missing_intent_keys_delivery_and_ambiguous_dates(
    command_env, change
):
    env, token, payload = command_env
    if "report" in change:
        payload = payload | {"report": payload["report"] | change["report"]}
    else:
        payload = payload | change
    response = _call(env, token, "generate_report_draft", payload)
    assert response.status_code == 200, response.text
    assert response.json()["result"]["isError"] is True
    assert "invalid_arguments" in response.json()["result"]["content"][0]["text"]


def test_status_read_survives_write_report_scope_removal_but_not_credential_revocation(
    command_env,
):
    from app.models.api_token import ApiToken

    env, token, payload = command_env
    response = _call(env, token, "generate_report_draft", payload)
    assert response.status_code == 200 and not response.json()["result"]["isError"], (
        response.text
    )
    data = response.json()["result"]["structuredContent"]["data"]
    args = {key: data[key] for key in ("report_id", "task_run_id")}
    with Session(env.engine) as db:
        credential = db.get(ApiToken, token.id)
        credential.scopes = ["read:mcp", "write:mcp", "read:reports"]
        db.commit()
    status = _call(env, token, "get_report_generation", args)
    assert status.status_code == 200 and not status.json()["result"]["isError"], (
        status.text
    )
    with Session(env.engine) as db:
        db.get(ApiToken, token.id).revoked_at = datetime.now(timezone.utc)
        db.commit()
    assert _call(env, token, "get_report_generation", args).status_code == 401
