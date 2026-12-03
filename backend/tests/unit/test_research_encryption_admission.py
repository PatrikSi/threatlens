"""Mandatory research secrets must be ciphertext, not merely legacy JSON shapes.

These are admission tests: all database/network boundaries are deliberately
unreachable. Existing report-authority integration tests cover current grants.
"""

import json
from types import SimpleNamespace
import uuid

import pytest

from app.core.api_errors import ApiHTTPException
from app.core.config import get_settings
from app.models.ai_task_run import AITaskRun
from app.models.report import Report
from app.models.research import ResearchConnector
from app.services import encrypted_data_inventory as inventory
from app.services import report_command_authority as commands
from app.services.ai_egress_data_policy import AIEgressPolicyError
from app.services.research_access import decrypt_research_state
from app.services.research_connectors import ResearchConnectorError, _credential
from app.services.secret_storage import decrypt_json, encrypt_json, is_encrypted_json


@pytest.fixture(autouse=True)
def synthetic_encryption_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_DATA_ENCRYPTION_KEY", "synthetic-admission-key-" + "x" * 32)
    monkeypatch.setenv("APP_DATA_ENCRYPTION_PREVIOUS_KEYS", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _false_wrapper(value):
    return {"_threatlens_encrypted": json.dumps(value)}


@pytest.mark.parametrize("value", [None, {}, {"question": "Synthetic question"}, _false_wrapper({"question": "Synthetic question"})])
def test_encryption_predicate_does_not_claim_plaintext_is_encrypted(value):
    assert not is_encrypted_json(value)


def test_valid_ciphertext_is_recognized_and_native_state_remains_readable():
    value = {"question": "Synthetic question", "evidence": []}
    encrypted = encrypt_json(value)
    assert is_encrypted_json(encrypted)
    assert decrypt_research_state(encrypted) == value


@pytest.mark.parametrize("state", [{"question": "Synthetic question"}, _false_wrapper({"question": "Synthetic question"}), {"_threatlens_encrypted": "enc:v1:invalid-token"}])
def test_native_state_rejects_plaintext_and_unreadable_ciphertext(state):
    with pytest.raises(ApiHTTPException) as rejected:
        decrypt_research_state(state)
    assert rejected.value.status_code == 503
    assert rejected.value.error_code == "research_payload_unavailable"


def _connector_secret():
    return {"version": 1, "endpoint": "https://source.example/mcp", "token": "SYNTHETIC_REMOTE_TOKEN"}


@pytest.mark.parametrize("kind", ["plaintext", "false_wrapper", "bad_ciphertext"])
def test_connector_credential_rejects_unencrypted_or_unreadable_imported_state(kind):
    secret = _connector_secret()
    value = {
        "plaintext": secret,
        "false_wrapper": _false_wrapper(secret),
        "bad_ciphertext": {"_threatlens_encrypted": "enc:v1:invalid-token"},
    }[kind]
    connector = SimpleNamespace(endpoint=secret["endpoint"], credential_encrypted=value)
    with pytest.raises(ResearchConnectorError) as rejected:
        _credential(connector)
    assert rejected.value.code == "research_connector_credential_unavailable"
    assert secret["token"] not in str(rejected.value)


def test_optional_connector_credential_and_valid_ciphertext_keep_their_contract():
    secret = _connector_secret()
    connector = SimpleNamespace(endpoint=secret["endpoint"], credential_encrypted=None)
    assert _credential(connector) is None
    connector.credential_encrypted = encrypt_json(secret)
    assert _credential(connector) == secret["token"]


class ReachedCurrentAuthorization(RuntimeError):
    """A valid seal must still reach the next, independent policy boundary."""


def _report_command_admission(monkeypatch, kind):
    owner, report_id, run_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    authority = commands.ReportCommandAuthority(
        principal_id=owner,
        credential={
            "credential_kind": "api_token",
            "credential_id": uuid.uuid4(),
            "permissions": ["read:reports", "write:reports"],
            "enforced": False,
            "allowed_label_ids": [],
        },
        required_permissions=("write:reports",),
    )
    execution = commands._ReportCommandExecution(
        task_run_id=run_id,
        report_id=report_id,
        authority=authority,
        force_review=True,
        no_delivery=True,
        sources=(),
    ).model_dump(mode="json")
    sealed = {
        "plaintext": execution,
        "false_wrapper": _false_wrapper(execution),
        "bad_ciphertext": {"_threatlens_encrypted": "enc:v1:invalid-token"},
        "ciphertext": encrypt_json(execution),
    }[kind]
    report = Report(
        id=report_id,
        owner_user_id=owner,
        review_required=True,
        delivery_requested=False,
        generation_context_json={commands.REPORT_COMMAND_POLICY_KEY: {
            "authority_required": True, "force_review": True, "no_delivery": True,
        }},
    )
    run = AITaskRun(
        id=run_id,
        actor_user_id=owner,
        report_id=report_id,
        task_type="report",
        status="running",
        metadata_json={commands.AUTHORITY_REQUIRED_KEY: True, commands.AUTHORITY_METADATA_KEY: sealed},
    )
    db = SimpleNamespace(get=lambda model, _identifier: {AITaskRun: run, Report: report}[model])

    def authorize(*_args, **_kwargs):
        raise ReachedCurrentAuthorization("Current authority must be checked")

    monkeypatch.setattr(commands, "authorize_report_command_authority", authorize)
    return db, authority, report_id, run_id


@pytest.mark.parametrize("kind", ["plaintext", "false_wrapper", "bad_ciphertext"])
@pytest.mark.parametrize("operation", ["provider", "status"])
def test_report_command_admission_rejects_unsealed_imports_before_policy_use(monkeypatch, kind, operation):
    db, authority, report_id, run_id = _report_command_admission(monkeypatch, kind)
    if operation == "provider":
        with pytest.raises(AIEgressPolicyError):
            commands.authorize_report_command_run(db, report_id=report_id, run_id=run_id)
    else:
        with pytest.raises(commands.ReportCommandAuthorityError):
            commands.authorize_report_command_status(db, report_id=report_id, run_id=run_id, authority=authority)


@pytest.mark.parametrize("operation", ["provider", "status"])
def test_valid_report_ciphertext_still_requires_current_authorization(monkeypatch, operation):
    db, authority, report_id, run_id = _report_command_admission(monkeypatch, "ciphertext")
    with pytest.raises(ReachedCurrentAuthorization):
        if operation == "provider":
            commands.authorize_report_command_run(db, report_id=report_id, run_id=run_id)
        else:
            commands.authorize_report_command_status(db, report_id=report_id, run_id=run_id, authority=authority)


@pytest.mark.parametrize("kind,encrypted_fields,unreadable", [("plaintext", 0, 1), ("false_wrapper", 0, 1), ("bad_ciphertext", 1, 1), ("ciphertext", 1, 0), ("optional", 0, 0)])
def test_required_secret_inventory_does_not_count_false_wrappers_as_ciphertext(monkeypatch, kind, encrypted_fields, unreadable):
    secret = _connector_secret()
    state = {
        "plaintext": secret,
        "false_wrapper": _false_wrapper(secret),
        "bad_ciphertext": {"_threatlens_encrypted": "enc:v1:invalid-token"},
        "ciphertext": encrypt_json(secret),
        "optional": None,
    }[kind]

    def rows(_db, _statement, *, order_columns, **_kwargs):
        return [(state,)] if order_columns[0].class_ is ResearchConnector else []

    monkeypatch.setattr(inventory, "_inventory_rows", rows)
    result = inventory._scan_research_secrets(object(), bounds=None)
    assert result.encrypted_fields == encrypted_fields
    assert result.unreadable_fields == unreadable
    assert result.total_records == (0 if kind == "optional" else 1)


def test_generic_legacy_json_reading_remains_explicitly_compatible():
    legacy = {"legacy": "non-sensitive imported metadata"}
    assert decrypt_json(legacy) == legacy
    assert decrypt_json(_false_wrapper(legacy)) == legacy
