"""Real authenticated native research acceptance; no model/network calls."""

from dataclasses import replace
from datetime import datetime, timezone
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.routes import research as routes
from app.core.config import get_settings
from app.models.ai_task_run import AITaskRun
from app.models.ai_workflow import AIWorkflowDispatch
from app.models.research import ResearchRun, ResearchSession
from app.models.report import Report
from app.models.user import User
from app.services import ai_config
from app.services.encrypted_data_inventory import scan_encrypted_data_inventory
from app.services.secret_storage import decrypt_json, is_encrypted_json


@pytest.fixture
def research_api(mcp_http_environment, monkeypatch):
    env = mcp_http_environment
    monkeypatch.setenv("RESEARCH_ENABLED", "true")
    get_settings.cache_clear()
    with Session(env.engine) as db:
        db.get(User, env.user_id).role = "analyst"
        active = replace(
            ai_config.load_active_ai_settings(db), ai_enabled=True, ai_configured=True
        )
        db.commit()
    # Model configuration is synthetic. Authentication, acceptance, evidence,
    # outbox, encryption, revision checks and database constraints are real.
    monkeypatch.setattr(ai_config, "load_active_ai_settings", lambda *_a, **_kw: active)
    monkeypatch.setattr(routes, "load_active_ai_settings", lambda *_a, **_kw: active)
    token = env.issue_token(
        ["read:research", "write:research", "read:items", "read:feeds"]
    )
    headers = {"Authorization": f"Bearer {token.value}"}
    yield env, headers
    with Session(env.engine) as db:
        reports = list(db.scalars(select(Report.id).where(Report.owner_user_id == env.user_id)))
        tasks = list(db.scalars(select(AITaskRun.id).where(AITaskRun.actor_user_id == env.user_id)))
        db.execute(
            delete(ResearchSession).where(ResearchSession.owner_user_id == env.user_id)
        )
        db.execute(delete(Report).where(Report.owner_user_id == env.user_id))
        db.execute(delete(AITaskRun).where(AITaskRun.actor_user_id == env.user_id))
        from app.services.data_access_retention import prune_deleted_resource_envelopes
        prune_deleted_resource_envelopes(db, resources=[*(('report', identifier) for identifier in reports), *(('ai_task_run', identifier) for identifier in tasks)])
        db.commit()


def _session(env, headers, title="Research"):
    response = env.client.post(
        "/v1/research/sessions",
        json={"title": title},
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _run(env, headers, session, **changes):
    body = {
        "question": "What does this accepted evidence support?",
        "expected_revision": session["revision"],
        "scope": {"item_ids": [str(env.item_id)]},
    }
    body.update(changes)
    return env.client.post(
        f"/v1/research/sessions/{session['id']}/runs",
        json=body,
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )


def test_research_accepts_frozen_sources_encrypted_authority_and_durable_outbox(
    research_api,
):
    env, headers = research_api
    session = _session(env, headers)
    response = _run(env, headers, session)
    assert response.status_code == 202, response.text
    data = response.json()
    assert data["status"] == "queued"
    assert data["answer_markdown"] is None
    assert data["scope"]["item_ids"] == [str(env.item_id)]
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(data["id"]))
        assert is_encrypted_json(run.authorization_encrypted)
        assert is_encrypted_json(run.payload_encrypted)
        assert is_encrypted_json(run.source_encrypted)
        assert [
            s["item_id"] for s in decrypt_json(run.payload_encrypted)["sources"]
        ] == [str(env.item_id)]
        assert run.deadline_at > datetime.now(timezone.utc)
        task = db.get(AITaskRun, run.ai_task_run_id)
        assert task.task_type == "research"
        assert task.actor_user_id == env.user_id
        assert task.data_access_lineage_complete
        assert db.get(AIWorkflowDispatch, task.id).state == "pending"
        inventory = scan_encrypted_data_inventory(db)
        assert inventory.durable_ai_authorizations.encrypted_fields >= 3
        assert inventory.durable_ai_authorizations.unreadable_fields == 0


def test_session_idempotency_rejects_changed_intent_and_run_replays_original_revision(
    research_api,
):
    env, headers = research_api
    key = str(uuid.uuid4())
    original = env.client.post(
        "/v1/research/sessions",
        json={"title": "Evidence"},
        headers={**headers, "Idempotency-Key": key},
    )
    assert original.status_code == 201
    assert (
        env.client.post(
            "/v1/research/sessions",
            json={"title": "Changed"},
            headers={**headers, "Idempotency-Key": key},
        ).status_code
        == 409
    )
    session = original.json()
    body = {
        "expected_revision": 1,
        "question": "Review these sources",
        "scope": {"item_ids": [str(env.item_id)]},
    }
    key = str(uuid.uuid4())
    first = env.client.post(
        f"/v1/research/sessions/{session['id']}/runs",
        json=body,
        headers={**headers, "Idempotency-Key": key},
    )
    again = env.client.post(
        f"/v1/research/sessions/{session['id']}/runs",
        json=body,
        headers={**headers, "Idempotency-Key": key},
    )
    assert first.status_code == again.status_code == 202
    assert first.json()["id"] == again.json()["id"]
    with Session(env.engine) as db:
        assert (
            len(
                list(
                    db.scalars(
                        select(ResearchRun).where(
                            ResearchRun.session_id == uuid.UUID(session["id"])
                        )
                    )
                )
            )
            == 1
        )


def test_missing_scopes_hidden_owners_and_closed_selection_inputs(research_api):
    env, headers = research_api
    session = _session(env, headers)
    narrow = env.issue_token(["read:research"])
    assert (
        env.client.get(
            "/v1/research/sessions", headers={"Authorization": f"Bearer {narrow.value}"}
        ).status_code
        == 403
    )
    machine = env.issue_service_token()
    assert (
        env.client.get(
            "/v1/research/sessions",
            headers={"Authorization": f"Bearer {machine.value}"},
        ).status_code
        == 403
    )
    assert (
        env.client.get(
            f"/v1/research/sessions/{uuid.uuid4()}", headers=headers
        ).status_code
        == 404
    )
    assert (
        _run(env, headers, session, scope={"item_ids": [str(uuid.uuid4())]}).status_code
        == 403
    )
    assert _run(env, headers, session, budget={"max_steps": 13}).status_code == 422
    assert _run(env, headers, session, question=" ").status_code == 422
    assert (
        env.client.post(
            "/v1/research/sessions",
            json={"title": " "},
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        ).status_code
        == 422
    )


def test_disabled_feature_keeps_saved_history_readable_and_blocks_new_work(
    research_api, monkeypatch
):
    env, headers = research_api
    session = _session(env, headers)
    monkeypatch.setenv("RESEARCH_ENABLED", "false")
    get_settings.cache_clear()
    assert (
        env.client.get(
            f"/v1/research/sessions/{session['id']}", headers=headers
        ).status_code
        == 200
    )
    assert _run(env, headers, session).status_code == 403
    capability = env.client.get("/v1/research/capabilities", headers=headers)
    assert capability.status_code == 200, capability.text
    assert capability.json()["enabled"] is False
    assert capability.json()["feeds"][0]["id"] == str(env.feed_id)


def test_session_delete_has_revision_and_active_work_preconditions(research_api):
    env, headers = research_api
    session = _session(env, headers)
    path = f"/v1/research/sessions/{session['id']}"
    assert (
        env.client.request(
            "DELETE", path, json={"expected_revision": 99}, headers=headers
        ).status_code
        == 409
    )
    assert (
        env.client.request(
            "DELETE", path, json={"expected_revision": 1}, headers=headers
        ).status_code
        == 204
    )
    assert env.client.get(path, headers=headers).status_code == 404
    session = _session(env, headers)
    accepted = _run(env, headers, session)
    assert accepted.status_code == 202
    assert (
        env.client.request(
            "DELETE",
            f"/v1/research/sessions/{session['id']}",
            json={"expected_revision": 2},
            headers=headers,
        ).status_code
        == 409
    )


def test_source_withdrawal_denies_context_but_owner_can_stop_with_stale_revision(
    research_api,
):
    from app.models.item import Item

    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    with Session(env.engine) as db:
        db.delete(db.get(Item, env.item_id))
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        run.revision += 3
        db.commit()
    path = f"/v1/research/runs/{accepted['id']}"
    denied = env.client.get(path, headers=headers)
    assert denied.status_code == 403
    stopped = env.client.post(
        path + "/cancel", json={"expected_revision": 1}, headers=headers
    )
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["cancel_requested"] is True
    assert set(stopped.json()) == {
        "id",
        "session_id",
        "revision",
        "status",
        "cancel_requested",
    }
    again = env.client.post(
        path + "/cancel", json={"expected_revision": 1}, headers=headers
    )
    assert again.json() == stopped.json()


def test_saved_baseline_context_requires_current_report_permission(research_api):
    from app.services.secret_storage import encrypt_json

    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        payload = decrypt_json(run.payload_encrypted)
        payload["report_references"] = [
            {"id": str(uuid.uuid4()), "editorial_version": 1}
        ]
        run.payload_encrypted = encrypt_json(payload)
        db.commit()
    response = env.client.get(f"/v1/research/runs/{accepted['id']}", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "research_evidence_unavailable"
    assert accepted["question"] not in response.text


def test_owned_minimal_status_and_cancellation_survive_item_scope_withdrawal(
    research_api,
):
    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    narrow = env.issue_token(["read:research", "write:research"])
    narrow_headers = {"Authorization": f"Bearer {narrow.value}"}
    path = f"/v1/research/runs/{accepted['id']}"
    assert env.client.get(path, headers=narrow_headers).status_code == 403
    status = env.client.get(path + "/status", headers=narrow_headers)
    assert status.status_code == 200
    assert set(status.json()) == {
        "id",
        "session_id",
        "revision",
        "status",
        "cancel_requested",
    }
    capability = env.client.get("/v1/research/capabilities", headers=narrow_headers)
    assert capability.status_code == 200
    assert capability.json()["can_write"] is False
    assert capability.json()["tools"] == []
    assert (
        env.client.post(
            path + "/cancel", json={"expected_revision": 1}, headers=narrow_headers
        ).json()["cancel_requested"]
        is True
    )
    assert (
        env.client.get(
            f"/v1/research/runs/{uuid.uuid4()}/status", headers=narrow_headers
        ).status_code
        == 404
    )


def test_research_report_acceptance_is_atomic_and_uses_only_frozen_articles(
    research_api, monkeypatch
):
    from app.models.report_source_item import ReportSourceItem
    from app.services import report_commands
    from app.services.secret_storage import encrypt_json

    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        run.status = "ready"
        payload = decrypt_json(run.payload_encrypted)
        payload["answer_markdown"] = "Evidence-backed synthetic completed run [S1]."
        run.payload_encrypted = encrypt_json(payload)
        task = db.get(AITaskRun, run.ai_task_run_id)
        task.status = "ready"
        task.finished_at = datetime.now(timezone.utc)
        db.get(AIWorkflowDispatch, task.id).state = "complete"
        active = replace(ai_config.load_active_ai_settings(db), reporting_enabled=True)
        db.commit()
    monkeypatch.setattr(routes, "active_reporting_settings", lambda _db: active)
    monkeypatch.setattr(
        report_commands, "_active_reporting_settings", lambda _db: active
    )
    token = env.issue_token(
        [
            "read:research",
            "write:research",
            "read:items",
            "read:reports",
            "write:reports",
        ]
    )
    headers = {
        "Authorization": f"Bearer {token.value}",
        "Idempotency-Key": str(uuid.uuid4()),
    }
    path = f"/v1/research/runs/{accepted['id']}"
    preview = env.client.post(path + "/report-preview", json={}, headers=headers)
    assert preview.status_code == 200, preview.text
    first = env.client.post(
        path + "/report-draft", json={"expected_revision": 1}, headers=headers
    )
    again = env.client.post(
        path + "/report-draft", json={"expected_revision": 1}, headers=headers
    )
    assert first.status_code == again.status_code == 202, (first.text, again.text)
    assert first.json()["report_id"] == again.json()["report_id"]
    other = env.client.post(
        path + "/report-draft",
        json={"expected_revision": 2},
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert other.status_code == 409
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        report = db.get(Report, run.report_id)
        assert str(report.id) == first.json()["report_id"]
        assert report.review_required and report.delivery_requested is False
        assert list(
            db.scalars(
                select(ReportSourceItem.item_id).where(
                    ReportSourceItem.report_id == report.id
                )
            )
        ) == [env.item_id]
        assert (
            len(
                list(
                    db.scalars(
                        select(Report).where(Report.owner_user_id == env.user_id)
                    )
                )
            )
            == 1
        )


@pytest.mark.parametrize("field", ["payload_encrypted", "source_encrypted"])
def test_plaintext_research_state_never_bypasses_encrypted_scope(research_api, field):
    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        setattr(run, field, decrypt_json(getattr(run, field)))
        db.commit()
    response = env.client.get(f"/v1/research/runs/{accepted['id']}", headers=headers)
    assert response.status_code == 503
    assert accepted["question"] not in response.text


@pytest.mark.parametrize("field", ["authorization_encrypted", "payload_encrypted", "source_encrypted"])
def test_inventory_detects_each_missing_required_field_among_encrypted_siblings(research_api, field):
    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        setattr(run, field, None)  # JSON null is valid SQL JSON despite NOT NULL.
        db.commit()
        inventory = scan_encrypted_data_inventory(db)
        assert inventory.durable_ai_authorizations.encrypted_fields >= 2
        assert inventory.durable_ai_authorizations.unreadable_fields >= 1


def test_report_reply_reauthorizes_original_credential_after_acceptance_commit(research_api, monkeypatch):
    from app.models.api_token import ApiToken
    from app.services import report_commands
    from app.services.secret_storage import encrypt_json
    env, headers = research_api
    session = _session(env, headers)
    accepted = _run(env, headers, session).json()
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        run.status = "ready"
        payload = decrypt_json(run.payload_encrypted)
        payload["answer_markdown"] = "Synthetic completed research [S1]."
        run.payload_encrypted = encrypt_json(payload)
        task = db.get(AITaskRun, run.ai_task_run_id)
        task.status = "ready"
        task.finished_at = datetime.now(timezone.utc)
        db.get(AIWorkflowDispatch, task.id).state = "complete"
        active = replace(ai_config.load_active_ai_settings(db), reporting_enabled=True)
        db.commit()
    monkeypatch.setattr(report_commands, "_active_reporting_settings", lambda _db: active)
    token = env.issue_token(["read:research", "write:research", "read:items", "read:reports", "write:reports"])
    original_queue = report_commands.queue_report_command

    def accept_then_revoke(db, **kwargs):
        command = original_queue(db, **kwargs)
        db.rollback()  # Release post-acceptance locks before emulating revocation.
        with Session(env.engine) as revoke_db:
            revoke_db.get(ApiToken, token.id).revoked_at = datetime.now(timezone.utc)
            revoke_db.commit()
        return command

    monkeypatch.setattr(report_commands, "queue_report_command", accept_then_revoke)
    response = env.client.post(f"/v1/research/runs/{accepted['id']}/report-draft", json={"expected_revision": 1},
        headers={"Authorization": f"Bearer {token.value}", "Idempotency-Key": str(uuid.uuid4())})
    assert response.status_code == 403, response.text
    with Session(env.engine) as db:
        run = db.get(ResearchRun, uuid.UUID(accepted["id"]))
        assert run.report_id is not None  # Accepted work stays durable.
        assert str(run.report_id) not in response.text  # Revoked grant receives no job handle.


def test_accepted_run_reply_rechecks_original_credential_after_commit(research_api, monkeypatch):
    from app.models.api_token import ApiToken
    env, headers = research_api
    session = _session(env, headers)
    original_fresh = routes._fresh_authority

    def revoke_before_response(db, authority, **kwargs):
        with Session(env.engine) as revoke_db:
            accepted = revoke_db.scalar(select(ResearchRun).where(ResearchRun.owner_user_id == env.user_id))
            assert accepted is not None  # The acceptance transaction already committed.
            revoke_db.get(ApiToken, authority.credential.credential_id).revoked_at = datetime.now(timezone.utc)
            revoke_db.commit()
        return original_fresh(db, authority, **kwargs)

    monkeypatch.setattr(routes, "_fresh_authority", revoke_before_response)
    response = _run(env, headers, session)
    assert response.status_code == 403, response.text
    with Session(env.engine) as db:
        accepted = db.scalar(select(ResearchRun).where(ResearchRun.owner_user_id == env.user_id))
        assert accepted is not None
        assert str(accepted.id) not in response.text
