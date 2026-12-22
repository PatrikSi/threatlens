"""Approved external reads bind admin policy, native intent and current authority."""

from contextlib import contextmanager
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.data_policy import (
    UNRESTRICTED_HANDLING_LABEL_ID,
    DataPolicyState,
    HandlingLabel,
)
from app.models.feed import Feed
from app.models.research import ResearchConnector, ResearchConnectorTool, ResearchRun
from app.services import research_connectors as service
from app.services.secret_storage import decrypt_json, encrypt_json, is_encrypted_json
from tests.integration.test_research_api import (
    research_api as research_fixture,
    _session,
    _run,
)
from tests.unit.test_research_mcp_client import DEFINITION

research_api = research_fixture


@pytest.fixture(autouse=True)
def restore_connector_policy(database_engine):
    # Autouse setup precedes the nested research/MCP fixtures. Its teardown runs
    # after their reports, tasks, provenance envelopes and feeds are removed, so
    # deleting fixture labels preserves the production RESTRICT foreign keys.
    with Session(database_engine) as db:
        original_ids = set(db.scalars(select(HandlingLabel.id)))
        state = db.get(DataPolicyState, 1)
        original_policy = {
            column.name: getattr(state, column.name)
            for column in DataPolicyState.__table__.columns
            if column.name != "id"
        }
    yield
    with Session(database_engine) as db:
        state = db.get(DataPolicyState, 1)
        for key, value in original_policy.items():
            setattr(state, key, value)
        db.execute(delete(HandlingLabel).where(HandlingLabel.id.not_in(original_ids)))
        db.commit()


@pytest.fixture
def connector_env(research_api, monkeypatch):
    env, research_headers = research_api
    monkeypatch.setenv("RESEARCH_EXTERNAL_MCP_ENABLED", "true")
    get_settings.cache_clear()
    from app.models.user import User

    with Session(env.engine) as db:
        db.get(User, env.user_id).role = "admin"
        db.commit()
    credential = env.issue_token(["read:integrations", "write:integrations"])
    admin_headers = {"Authorization": "Bearer " + credential.value}
    requests = []
    definitions = [DEFINITION]

    @contextmanager
    def remote(**kwargs):
        requests.append(("connect", kwargs))

        class Peer:
            def list_tools(self):
                requests.append(("list", None))
                return definitions

            def call_tool(self, name, arguments):
                requests.append(("call", (name, arguments)))
                return {
                    "data": {
                        "tool": name,
                        "content": [
                            {"type": "text", "text": "Synthetic external evidence."}
                        ],
                        "structured_content": None,
                    },
                    "provenance": {"content_trust": "untrusted_remote_content"},
                }

        yield Peer()

    monkeypatch.setattr(service, "research_mcp_connection", remote)
    response = env.client.post(
        "/v1/research/connectors",
        headers=admin_headers,
        json={
            "name": "Approved source",
            "endpoint": "https://approved.example/mcp",
            "credential": "SYNTHETIC_REMOTE_SECRET",
            "enabled": True,
            "allowed_label_ids": [str(UNRESTRICTED_HANDLING_LABEL_ID)],
            "result_handling_label_id": str(UNRESTRICTED_HANDLING_LABEL_ID),
        },
    )
    assert response.status_code == 201, response.text
    connector = response.json()
    yield env, research_headers, admin_headers, connector, requests, definitions
    with Session(env.engine) as db:
        connector = db.get(ResearchConnector, uuid.UUID(connector["id"]))
        if connector:
            db.delete(connector)
        db.commit()


def _discover(fixture, connector=None):
    env, _, headers, initial, _, _ = fixture
    connector = connector or initial
    response = env.client.post(
        f"/v1/research/connectors/{connector['id']}/discover",
        headers=headers,
        json={"revision": connector["revision"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _approve(fixture, connector, *, approved=True, confirmed=True):
    env, _, headers, _, _, _ = fixture
    tool = connector["tools"][0]
    return env.client.post(
        f"/v1/research/connectors/{connector['id']}/tools/{tool['id']}/approval",
        headers=headers,
        json={
            "connector_revision": connector["revision"],
            "expected_approval_revision": tool["approval_revision"],
            "schema_digest": tool["schema_digest"],
            "approved": approved,
            "read_only_confirmed": confirmed,
        },
    )


def _accepted_run(fixture, connector):
    env, headers, _, _, _, _ = fixture
    session = _session(env, headers)
    response = _run(
        env, headers, session, external_tool_ids=[connector["tools"][0]["id"]]
    )
    assert response.status_code == 202, response.text
    return uuid.UUID(response.json()["id"])


def _call(fixture, run_id, tool_id, arguments=None):
    env = fixture[0]
    with Session(env.engine) as db:
        run = db.get(ResearchRun, run_id)
        run.status = "running"
        db.commit()
        return service.call_approved_research_tool(
            db,
            run=run,
            tool_id=uuid.UUID(tool_id),
            arguments=arguments or {"q": "lookup"},
        )


def test_admin_creation_encrypts_secret_and_discovery_never_auto_approves(
    connector_env,
):
    env, headers, admin, connector, requests, _ = connector_env
    assert "SYNTHETIC_REMOTE_SECRET" not in str(connector)
    assert connector["credential_configured"] is True
    with Session(env.engine) as db:
        stored = db.get(ResearchConnector, uuid.UUID(connector["id"]))
        assert is_encrypted_json(stored.credential_encrypted)
        assert decrypt_json(stored.credential_encrypted)["endpoint"] == stored.endpoint
    assert requests == []
    listed = env.client.get("/v1/research/connectors", headers=headers)
    assert listed.status_code == 403
    discovered = _discover(connector_env)
    assert discovered["revision"] == connector["revision"] + 1
    assert discovered["tools"][0]["approved"] is False
    assert discovered["tools"][0]["approval_block_reason"] is None
    assert discovered["tools"][0]["definition"] == DEFINITION
    assert "SYNTHETIC_REMOTE_SECRET" not in str(discovered)
    native_session = _session(env, headers)
    denied = _run(
        env, headers, native_session, external_tool_ids=[discovered["tools"][0]["id"]]
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "research_tool_unavailable"
    assert _approve(connector_env, discovered, confirmed=False).status_code == 422
    assert _approve(connector_env, discovered).status_code == 200
    assert requests[0][1]["credential"] == "SYNTHETIC_REMOTE_SECRET"


def test_per_run_opt_in_executes_exact_tool_and_revoke_reapprove_does_not_restore_grant(
    connector_env,
):
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    tool = connector["tools"][0]
    result = _call(connector_env, run_id, tool["id"])
    assert result["data"]["tool"] == "lookup"
    assert connector_env[4][-1] == ("call", ("lookup", {"q": "lookup"}))
    revoked = _approve(connector_env, connector, approved=False)
    assert revoked.status_code == 200
    stale_approval = _approve(connector_env, connector)
    assert stale_approval.status_code == 409, stale_approval.text
    renewed = _approve(connector_env, revoked.json())
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["tools"][0]["approval_revision"] > tool["approval_revision"]
    stale_revocation = _approve(connector_env, revoked.json(), approved=False)
    assert stale_revocation.status_code == 409, stale_revocation.text
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, tool["id"])
    assert error.value.code == "research_tool_changed"


def test_runtime_rediscovery_detects_remote_schema_change_before_call(connector_env):
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    connector_env[5][0] = DEFINITION | {"description": "Changed remote meaning"}
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, connector["tools"][0]["id"])
    assert error.value.code == "research_tool_changed"
    assert not any(method == "call" for method, _ in connector_env[4])


def test_endpoint_change_requires_credential_action_and_invalidates_approvals(
    connector_env,
):
    env, _, headers, _, _, _ = connector_env
    connector = _approve(connector_env, _discover(connector_env)).json()
    update = {
        key: connector[key]
        for key in (
            "revision",
            "name",
            "endpoint",
            "enabled",
            "allowed_label_ids",
            "result_handling_label_id",
        )
    }
    update["endpoint"] = "https://different.example/mcp"
    response = env.client.put(
        f"/v1/research/connectors/{connector['id']}", headers=headers, json=update
    )
    assert response.status_code == 422, response.text
    response = env.client.put(
        f"/v1/research/connectors/{connector['id']}",
        headers=headers,
        json=update | {"clear_credential": True},
    )
    assert response.status_code == 200, response.text
    assert not response.json()["credential_configured"]
    assert response.json()["revision"] > connector["revision"]
    with Session(env.engine) as db:
        assert not db.get(
            ResearchConnectorTool, uuid.UUID(connector["tools"][0]["id"])
        ).approved


def test_runtime_rejects_undeclared_arguments_without_network_io(connector_env):
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    before = len(connector_env[4])
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(
            connector_env,
            run_id,
            connector["tools"][0]["id"],
            {"q": "lookup", "url": "https://other.example/"},
        )
    assert error.value.code == "research_tool_arguments_invalid"
    assert len(connector_env[4]) == before


def test_captured_restricted_source_label_cannot_be_laundered_to_public(connector_env):
    env = connector_env[0]
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    with Session(env.engine) as db:
        restricted = HandlingLabel(
            key="captured-" + uuid.uuid4().hex[:12],
            name="Captured restricted",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(restricted)
        db.flush()
        run = db.get(ResearchRun, run_id)
        snapshot = decrypt_json(run.source_encrypted)
        snapshot[0][2] = str(restricted.id)
        run.source_encrypted = encrypt_json(snapshot)
        db.commit()
    before = len(connector_env[4])
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, connector["tools"][0]["id"])
    assert error.value.code == "research_external_labels_denied"
    assert len(connector_env[4]) == before


def test_current_label_change_and_empty_allowlist_are_enforced_even_with_policy_off(
    connector_env,
):
    env = connector_env[0]
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    with Session(env.engine) as db:
        label = HandlingLabel(
            key="current-" + uuid.uuid4().hex[:12],
            name="Current restricted",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(label)
        db.flush()
        db.get(Feed, env.feed_id).handling_label_id = label.id
        db.commit()
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, connector["tools"][0]["id"])
    assert error.value.code == "research_external_labels_denied"
    with Session(env.engine) as db:
        stored = db.get(ResearchConnector, uuid.UUID(connector["id"]))
        stored.allowed_label_ids = []
        db.commit()
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, connector["tools"][0]["id"])
    assert error.value.code == "research_external_labels_denied"


def test_missing_deadline_and_unselected_tools_never_perform_external_io(connector_env):
    env = connector_env[0]
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    before = len(connector_env[4])
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, str(uuid.uuid4()))
    assert error.value.code == "research_tool_not_selected"
    with Session(env.engine) as db:
        db.get(ResearchRun, run_id).deadline_at = None
        db.commit()
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, connector["tools"][0]["id"])
    assert error.value.code == "research_deadline_exceeded"
    assert len(connector_env[4]) == before


def test_baseline_captured_labels_constrain_acceptance_beyond_current_article_labels(
    connector_env,
):
    from datetime import datetime, timezone
    from app.models.report import Report
    from app.models.user import User
    from app.services.authorization import authorization_context_for_user
    from app.services.data_access_policy import data_access_context_for_authorization
    from app.services.data_access_envelopes import (
        DataAccessSourceInput,
        put_data_access_envelope_sources,
    )

    env = connector_env[0]
    connector = _approve(connector_env, _discover(connector_env)).json()
    with Session(env.engine) as db:
        label = HandlingLabel(
            key="baseline-" + uuid.uuid4().hex[:12],
            name="Retained baseline restriction",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        now = datetime.now(timezone.utc)
        report = Report(
            title="Restricted retained baseline",
            owner_user_id=env.user_id,
            status="ready",
            period_start=now,
            period_end=now,
        )
        db.add_all([label, report])
        db.flush()
        feed = db.get(Feed, env.feed_id)
        feed.handling_label_id = label.id
        db.flush()
        put_data_access_envelope_sources(
            db,
            resource_type="report",
            resource_id=report.id,
            sources=[
                DataAccessSourceInput(
                    source_type="item",
                    source_id=str(env.item_id),
                    source_version="1",
                    source_feed_id=env.feed_id,
                    handling_label_id=label.id,
                    captured_policy_revision=1,
                )
            ],
        )
        feed.handling_label_id = UNRESTRICTED_HANDLING_LABEL_ID
        db.flush()
        user = db.get(User, env.user_id)
        access = data_access_context_for_authorization(
            db, authorization_context_for_user(db, user)
        )
        with pytest.raises(service.ResearchConnectorError) as error:
            service.capture_research_tool_grants(
                db,
                tool_ids=[uuid.UUID(connector["tools"][0]["id"])],
                data_access=access,
                source_ids=[env.item_id],
                report_ids=[report.id],
            )
        assert error.value.code == "research_external_labels_denied"


def test_external_only_question_requires_unrestricted_destination_and_current_grant(
    connector_env,
):
    env, headers, _, _, _, _ = connector_env
    connector = _approve(connector_env, _discover(connector_env)).json()
    session = _session(env, headers)
    accepted = _run(
        env,
        headers,
        session,
        scope={"feed_ids": [str(uuid.uuid4())]},
        external_tool_ids=[connector["tools"][0]["id"]],
    )
    assert accepted.status_code == 202, accepted.text
    run_id = uuid.UUID(accepted.json()["id"])
    with Session(env.engine) as db:
        run = db.get(ResearchRun, run_id)
        assert decrypt_json(run.payload_encrypted)["sources"] == []
        assert decrypt_json(run.source_encrypted) == []
    result = _call(connector_env, run_id, connector["tools"][0]["id"])
    assert result["data"]["tool"] == "lookup"
    with Session(env.engine) as db:
        label = HandlingLabel(
            key="question-" + uuid.uuid4().hex[:12],
            name="Restricted destination",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(label)
        db.flush()
        db.get(ResearchConnector, uuid.UUID(connector["id"])).allowed_label_ids = [
            str(label.id)
        ]
        db.commit()
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, connector["tools"][0]["id"])
    assert error.value.code == "research_external_labels_denied"


def test_question_only_fallback_honors_enforced_caller_label_scope():
    from app.services.data_access_policy import DataAccessContext

    access = DataAccessContext(
        mode="enforced",
        policy_revision=1,
        coverage_version=1,
        principal_type="user",
        principal_id=uuid.uuid4(),
        principal_eligible=True,
        allowed_label_ids=frozenset(),
    )
    with pytest.raises(service.ResearchConnectorError) as error:
        service._question_only_labels(access)
    assert error.value.code == "research_external_labels_denied"


def test_declared_result_floor_is_captured_before_planning_and_requires_actor_clearance(
    connector_env,
):
    from datetime import datetime, timezone
    from app.models.data_policy import (
        DataAccessEnvelope,
        DataAccessEnvelopeSource,
        DataPolicyState,
    )
    from app.models.user import User
    from sqlalchemy import select

    env, headers, admin, initial, requests, _ = connector_env
    with Session(env.engine) as db:
        result_label = HandlingLabel(
            key="result-" + uuid.uuid4().hex[:12],
            name="Private remote results",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(result_label)
        db.commit()
        label_id = result_label.id
    update = {
        key: initial[key]
        for key in (
            "revision",
            "name",
            "endpoint",
            "protocol_version",
            "enabled",
            "allowed_label_ids",
            "result_handling_label_id",
        )
    }
    update["result_handling_label_id"] = str(label_id)
    update["allowed_label_ids"] = [str(UNRESTRICTED_HANDLING_LABEL_ID), str(label_id)]
    changed = env.client.put(
        f"/v1/research/connectors/{initial['id']}", headers=admin, json=update
    )
    assert changed.status_code == 200, changed.text
    connector = _approve(connector_env, _discover(connector_env, changed.json())).json()
    private_run_id = _accepted_run(connector_env, connector)
    with Session(env.engine) as db:
        run = db.get(ResearchRun, private_run_id)
        grant = decrypt_json(run.payload_encrypted)["tool_grants"][
            connector["tools"][0]["id"]
        ]
        assert grant["result_handling_label_id"] == str(label_id)
        sources = db.execute(
            select(
                DataAccessEnvelopeSource.handling_label_id,
                DataAccessEnvelopeSource.source_type,
                DataAccessEnvelopeSource.source_version,
            )
            .join(
                DataAccessEnvelope,
                DataAccessEnvelope.id == DataAccessEnvelopeSource.envelope_id,
            )
            .where(
                DataAccessEnvelope.resource_type == "ai_task_run",
                DataAccessEnvelope.resource_id == run.ai_task_run_id,
            )
        ).all()
        assert any(
            row.handling_label_id == label_id
            and row.source_type == "research_mcp_result"
            and row.source_version.startswith("v1:")
            for row in sources
        )
        assert run.status == "queued"
        db.get(User, env.user_id).role = "analyst"
        state = db.get(DataPolicyState, 1)
        prior_policy = {
            key: getattr(state, key)
            for key in (
                "mode",
                "revision",
                "coverage_version",
                "enforced_at",
                "enforced_by_user_id",
                "updated_by_user_id",
                "updated_at",
            )
        }
        state.mode = "enforced"
        state.coverage_version = 1
        state.revision += 1
        state.enforced_at = datetime.now(timezone.utc)
        state.enforced_by_user_id = env.user_id
        state.updated_by_user_id = env.user_id
        db.commit()
    try:
        assert (
            env.client.get(
                f"/v1/research/runs/{private_run_id}", headers=headers
            ).status_code
            == 403
        )
        capabilities = env.client.get("/v1/research/capabilities", headers=headers)
        assert capabilities.status_code == 200, capabilities.text
        assert all(
            tool["id"] != connector["tools"][0]["id"]
            for tool in capabilities.json()["tools"]
        )
        session = _session(env, headers)
        denied = _run(
            env, headers, session, external_tool_ids=[connector["tools"][0]["id"]]
        )
        assert denied.status_code == 403, denied.text
        assert denied.json()["error"]["code"] == "research_result_label_denied"
        assert not any(method == "call" for method, _ in requests)
    finally:
        with Session(env.engine) as db:
            state = db.get(DataPolicyState, 1)
            for key, value in prior_policy.items():
                setattr(state, key, value)
            db.commit()


def test_all_selected_result_floors_constrain_each_destination_at_acceptance_and_runtime(
    connector_env,
):
    env, headers, admin, initial, requests, _ = connector_env
    public = _approve(connector_env, _discover(connector_env)).json()
    with Session(env.engine) as db:
        label = HandlingLabel(
            key="combined-" + uuid.uuid4().hex[:12],
            name="Combined private results",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(label)
        db.commit()
        private_id = str(label.id)
    allowed = [str(UNRESTRICTED_HANDLING_LABEL_ID), private_id]
    response = env.client.post(
        "/v1/research/connectors",
        headers=admin,
        json={
            "name": "Private source",
            "endpoint": "https://private.example/mcp",
            "enabled": True,
            "allowed_label_ids": allowed,
            "result_handling_label_id": private_id,
        },
    )
    assert response.status_code == 201, response.text
    private = response.json()
    try:
        private = _approve(connector_env, _discover(connector_env, private)).json()
        tool_ids = [public["tools"][0]["id"], private["tools"][0]["id"]]
        session = _session(env, headers)
        denied = _run(env, headers, session, external_tool_ids=tool_ids)
        assert denied.status_code == 403, denied.text
        assert denied.json()["error"]["code"] == "research_external_labels_denied"
        assert not any(method == "call" for method, _ in requests)
        update = {
            key: public[key]
            for key in (
                "revision",
                "name",
                "endpoint",
                "protocol_version",
                "enabled",
                "allowed_label_ids",
                "result_handling_label_id",
            )
        }
        update["allowed_label_ids"] = allowed
        changed = env.client.put(
            f"/v1/research/connectors/{public['id']}", headers=admin, json=update
        )
        assert changed.status_code == 200, changed.text
        public = _approve(
            connector_env, _discover(connector_env, changed.json())
        ).json()
        accepted = _run(env, headers, session, external_tool_ids=tool_ids)
        assert accepted.status_code == 202, accepted.text
        run_id = uuid.UUID(accepted.json()["id"])
        assert (
            _call(connector_env, run_id, public["tools"][0]["id"])["data"]["tool"]
            == "lookup"
        )
        assert (
            _call(connector_env, run_id, private["tools"][0]["id"])["data"]["tool"]
            == "lookup"
        )
        # Simulate narrowed current disclosure policy independently of revision
        # checks: the other selected tool's result must still constrain egress.
        with Session(env.engine) as db:
            db.get(ResearchConnector, uuid.UUID(public["id"])).allowed_label_ids = [
                str(UNRESTRICTED_HANDLING_LABEL_ID)
            ]
            db.commit()
        before = len(requests)
        with pytest.raises(service.ResearchConnectorError) as error:
            _call(connector_env, run_id, public["tools"][0]["id"])
        assert error.value.code == "research_external_labels_denied"
        assert len(requests) == before
    finally:
        with Session(env.engine) as db:
            db.delete(db.get(ResearchConnector, uuid.UUID(private["id"])))
            db.commit()


def test_tool_with_unpermitted_own_result_floor_is_hidden_and_cannot_be_selected(
    connector_env,
):
    env, headers, admin, initial, requests, _ = connector_env
    with Session(env.engine) as db:
        label = HandlingLabel(
            key="self-" + uuid.uuid4().hex[:12],
            name="Unpermitted own results",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(label)
        db.commit()
        private_id = str(label.id)
    update = {
        key: initial[key]
        for key in (
            "revision",
            "name",
            "endpoint",
            "protocol_version",
            "enabled",
            "allowed_label_ids",
            "result_handling_label_id",
        )
    }
    update["result_handling_label_id"] = private_id
    changed = env.client.put(
        f"/v1/research/connectors/{initial['id']}", headers=admin, json=update
    )
    assert changed.status_code == 200, changed.text
    connector = _approve(connector_env, _discover(connector_env, changed.json())).json()
    capabilities = env.client.get("/v1/research/capabilities", headers=headers)
    assert capabilities.status_code == 200, capabilities.text
    assert all(
        tool["id"] != connector["tools"][0]["id"]
        for tool in capabilities.json()["tools"]
    )
    denied = _run(
        env,
        headers,
        _session(env, headers),
        external_tool_ids=[connector["tools"][0]["id"]],
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "research_external_labels_denied"
    assert not any(method == "call" for method, _ in requests)


def test_http_updates_take_exclusive_policy_fence_before_shared_authority_and_serialize(
    connector_env,
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    from sqlalchemy import event

    env, _, admin, initial, requests, _ = connector_env
    with Session(env.engine) as db:
        restricted = HandlingLabel(
            key="serialized-" + uuid.uuid4().hex[:12],
            name="Serialized private results",
            is_active=True,
            is_unrestricted=False,
            is_system=False,
            revision=1,
        )
        db.add(restricted)
        db.commit()
        restricted_id = str(restricted.id)
        prior_revision = db.get(DataPolicyState, 1).revision

    def payload(connector, **changes):
        return {
            key: connector[key]
            for key in (
                "revision",
                "name",
                "endpoint",
                "protocol_version",
                "enabled",
                "allowed_label_ids",
                "result_handling_label_id",
            )
        } | changes

    observed = []

    def observe_policy_lock(
        _connection, _cursor, statement, _parameters, _context, _many
    ):
        sql = statement.upper()
        if "DATA_POLICY_STATE" in sql:
            if "FOR UPDATE" in sql:
                observed.append("exclusive")
            elif "FOR SHARE" in sql:
                observed.append("shared")

    event.listen(env.engine, "before_cursor_execute", observe_policy_lock)
    try:
        response = env.client.put(
            f"/v1/research/connectors/{initial['id']}",
            headers=admin,
            json=payload(
                initial,
                name="First updated connector",
                result_handling_label_id=restricted_id,
                allowed_label_ids=[str(UNRESTRICTED_HANDLING_LABEL_ID), restricted_id],
            ),
        )
    finally:
        event.remove(env.engine, "before_cursor_execute", observe_policy_lock)
    assert response.status_code == 200, response.text
    assert observed and observed[0] == "exclusive", observed
    first = response.json()
    with Session(env.engine) as db:
        assert db.get(DataPolicyState, 1).revision == prior_revision + 1
    created = env.client.post(
        "/v1/research/connectors",
        headers=admin,
        json={
            "name": "Second connector",
            "endpoint": "https://second.example/mcp",
            "allowed_label_ids": [str(UNRESTRICTED_HANDLING_LABEL_ID)],
            "result_handling_label_id": str(UNRESTRICTED_HANDLING_LABEL_ID),
        },
    )
    assert created.status_code == 201, created.text
    second = created.json()
    try:
        barrier, mutex = Barrier(2), Lock()
        aligned = set()

        def align_exclusive_requests(
            connection, _cursor, statement, _parameters, _context, _many
        ):
            sql = statement.upper()
            if "DATA_POLICY_STATE" not in sql or "FOR UPDATE" not in sql:
                return
            with mutex:
                first_on_connection = id(connection) not in aligned
                aligned.add(id(connection))
            if first_on_connection:
                # Align BEFORE PostgreSQL acquires the exclusive lock. An old
                # dependency that already held SHARE would deadlock at upgrade.
                barrier.wait(timeout=5)

        def update(connector):
            return env.client.put(
                f"/v1/research/connectors/{connector['id']}",
                headers=admin,
                json=payload(
                    connector,
                    name=connector["name"] + " concurrent update",
                ),
            )

        event.listen(env.engine, "before_cursor_execute", align_exclusive_requests)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    pool.submit(update, connector) for connector in (first, second)
                ]
                responses = [future.result(timeout=15) for future in futures]
        finally:
            event.remove(env.engine, "before_cursor_execute", align_exclusive_requests)
        assert [response.status_code for response in responses] == [200, 200], [
            response.text for response in responses
        ]
        assert [response.json()["revision"] for response in responses] == [
            first["revision"] + 1,
            second["revision"] + 1,
        ]
        with Session(env.engine) as db:
            assert db.get(DataPolicyState, 1).revision == prior_revision + 1
        assert requests == []
    finally:
        with Session(env.engine) as db:
            db.delete(db.get(ResearchConnector, uuid.UUID(second["id"])))
            db.commit()


def test_deployment_policy_revokes_existing_tool_even_after_acceptance(connector_env, monkeypatch):
    env, headers, admin, _, requests, _ = connector_env
    monkeypatch.setenv("OUTBOUND_CONNECTOR_ORIGINS_JSON", '{"research_mcp":["https://approved.example"]}')
    get_settings.cache_clear()
    connector = _approve(connector_env, _discover(connector_env)).json()
    run_id = _accepted_run(connector_env, connector)
    tool_id = connector["tools"][0]["id"]
    requests.clear()

    monkeypatch.setenv("OUTBOUND_CONNECTOR_ORIGINS_JSON", '{"ai":["https://approved.example"]}')
    get_settings.cache_clear()
    capabilities = env.client.get("/v1/research/capabilities", headers=headers)
    assert capabilities.status_code == 200
    assert not any(tool["id"] == tool_id for tool in capabilities.json()["tools"])
    listed = env.client.get("/v1/research/connectors", headers=admin)
    assert listed.status_code == 200
    view = next(item for item in listed.json()["items"] if item["id"] == connector["id"])
    assert "destination policy" in view["credential_error"]
    response = env.client.post(
        f"/v1/research/connectors/{connector['id']}/discover",
        headers=admin, json={"revision": connector["revision"]},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "research_destination_denied"
    with pytest.raises(service.ResearchConnectorError) as error:
        _call(connector_env, run_id, tool_id)
    assert error.value.code == "research_tool_unavailable"
    assert requests == []


def test_capability_limit_counts_only_authorized_usable_tools(connector_env, monkeypatch):
    env, headers, _, _, requests, _ = connector_env
    monkeypatch.setenv(
        "OUTBOUND_CONNECTOR_ORIGINS_JSON", '{"research_mcp":["https://approved.example"]}'
    )
    get_settings.cache_clear()
    # Deterministic connector order, with a full revoked catalog before
    # authorized entries and one stale definition inside the next page.
    identifiers = sorted(uuid.uuid4() for _ in range(4))
    catalogs = [("revoked", 50), ("unlabeled", 1), ("approved", 50), ("more", 2)]
    try:
        with Session(env.engine) as db:
            for identifier, (name, count) in zip(identifiers, catalogs, strict=True):
                host = "revoked" if name == "revoked" else "approved"
                labels = [] if name == "unlabeled" else [str(UNRESTRICTED_HANDLING_LABEL_ID)]
                db.add(ResearchConnector(
                    id=identifier, name=name, endpoint=f"https://{host}.example/mcp",
                    enabled=True, allowed_label_ids=labels,
                    result_handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID,
                ))
                db.flush()
                for index in range(count):
                    definition = DEFINITION | {"name": f"lookup{index:02}"}
                    stale = name == "approved" and index == 0
                    db.add(ResearchConnectorTool(
                        connector_id=identifier, connector_revision=1, approved=True,
                        name=definition["name"], description=definition["description"],
                        input_schema=definition["inputSchema"], definition_json=definition,
                        schema_digest="0" * 64 if stale else service.digest(definition),
                    ))
            db.commit()

        response = env.client.get("/v1/research/capabilities", headers=headers)
        assert response.status_code == 200, response.text
        assert [row["name"] for row in response.json()["tools"]] == [
            *(f"approved: lookup{i:02}" for i in range(1, 50)),
            "more: lookup00",
        ]
        assert requests == []
    finally:
        with Session(env.engine) as db:
            db.execute(delete(ResearchConnector).where(ResearchConnector.id.in_(identifiers)))
            db.commit()
