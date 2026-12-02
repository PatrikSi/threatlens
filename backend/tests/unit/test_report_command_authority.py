"""Credential expiry, delegation and immutable source boundaries for commands."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from app.core.config import get_settings
from app.core.security import generate_api_token
from app.models.api_token import ApiToken
from app.models.mcp_oauth import MCPDelegation, MCPOAuthClient
from app.services.auth_sessions import create_auth_session
from app.services.authorization import authorization_context_for_user
from app.services.data_access_policy import data_access_context_for_authorization
from app.services.export_job_access import ExportJobAccessDenied
from app.services.report_command_authority import (
    ReportCommandAuthority,
    authorize_report_command_authority,
    capture_report_command_authority,
)
from app.services.secret_storage import decrypt_json, encrypt_json


def _token_authority(db, user, *, scopes=None, delegated=False, cap=None):
    scopes = scopes or ["write:reports", "read:items", "read:reports"]
    _, prefix, digest = generate_api_token()
    token = ApiToken(
        user_id=user.id, name="Durable command test",
        token_prefix="tlmcp_" + uuid.uuid4().hex[:16] if delegated else prefix,
        token_hash=digest, scopes=scopes,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
    )
    db.add(token)
    db.flush()
    client = None
    if delegated:
        client = MCPOAuthClient(name="Command client", redirect_uris=["https://client.test/callback"])
        db.add(client)
        db.flush()
        db.add(MCPDelegation(
            token_id=token.id, client_id=client.id,
            resource="https://threatlens.test/api/v1/mcp",
            label_cap_json=cap or {"enforced": True, "allowed_label_ids": []},
        ))
        db.flush()
    authorization = authorization_context_for_user(db, user, credential_scopes=scopes)
    access = data_access_context_for_authorization(db, authorization)
    authority = capture_report_command_authority(
        db, authorization=authorization, data_access=access,
        credential_kind="api_token", credential_id=token.id,
    )
    db.commit()
    return token, authority, client


def test_authority_encrypts_identifiers_and_ceilings_without_bearer_values(db_session, seed_users):
    token, authority, _ = _token_authority(db_session, seed_users["analyst"])
    sealed = encrypt_json(authority.model_dump(mode="json"))
    assert str(token.id) not in str(sealed)
    restored = ReportCommandAuthority.model_validate(decrypt_json(sealed))
    assert restored == authority
    assert "token_hash" not in str(authority.model_dump())
    assert "token_prefix" not in str(authority.model_dump())


@pytest.mark.parametrize("transition", ["expired", "revoked", "scope_removed", "offboarded", "wrong_owner"])
def test_execution_rechecks_credential_and_principal_transitions(db_session, seed_users, transition):
    token, authority, _ = _token_authority(db_session, seed_users["analyst"])
    if transition == "expired":
        token.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    elif transition == "revoked":
        token.revoked_at = datetime.now(timezone.utc)
    elif transition == "scope_removed":
        token.scopes = ["read:items"]
    elif transition == "offboarded":
        seed_users["analyst"].is_active = False
    else:
        token.user_id = seed_users["admin"].id
    db_session.commit()
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_authority(db_session, authority=authority)


def test_later_credential_scope_addition_does_not_expand_original_ceiling(db_session, seed_users):
    token, authority, _ = _token_authority(db_session, seed_users["analyst"], scopes=["write:reports"])
    token.scopes = ["write:reports", "read:items"]
    db_session.commit()
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_authority(
            db_session, authority=authority, required_permissions=("read:items",),
        )


def test_original_handling_cap_remains_enforced_after_policy_context_expands(db_session, seed_users):
    token, original, _ = _token_authority(db_session, seed_users["analyst"])
    narrowed = original.model_copy(update={
        "credential": original.credential.model_copy(update={
            "enforced": True, "allowed_label_ids": frozenset(),
        }),
    })
    _, access = authorize_report_command_authority(db_session, authority=narrowed)
    assert access.enforced
    assert access.allowed_label_ids == frozenset()
    assert token.id == narrowed.credential.credential_id


def test_browser_session_version_revocation_stops_accepted_execution(db_session, seed_users):
    user = seed_users["analyst"]
    created = create_auth_session(
        db_session, user_id=user.id, auth_method="local", mfa_method=None,
        client_ip=None, user_agent=None,
    )
    authorization = authorization_context_for_user(db_session, user)
    access = data_access_context_for_authorization(db_session, authorization)
    authority = capture_report_command_authority(
        db_session, authorization=authorization, data_access=access,
        credential_kind="session_cookie", credential_id=created.session.id,
    )
    db_session.commit()
    user.auth_token_version += 1
    db_session.commit()
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_authority(db_session, authority=authority)


@pytest.fixture
def delegated_command_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mcp_enabled", True)
    monkeypatch.setattr(settings, "mcp_oauth_enabled", True)
    monkeypatch.setattr(settings, "public_app_url", "https://threatlens.test")
    return settings


def test_delegation_consent_cap_overrides_uncapped_input_context(
    db_session, seed_users, delegated_command_settings,
):
    _, authority, _ = _token_authority(db_session, seed_users["analyst"], delegated=True)
    assert authority.delegation is not None
    _, access = authorize_report_command_authority(db_session, authority=authority)
    assert access.enforced
    assert access.allowed_label_ids == frozenset()


@pytest.mark.parametrize("transition", ["client_revoked", "grant_missing", "resource_changed", "cap_changed", "oauth_disabled"])
def test_delegated_execution_rechecks_grant_client_resource_and_consent(
    db_session, seed_users, delegated_command_settings, transition,
):
    token, authority, client = _token_authority(db_session, seed_users["analyst"], delegated=True)
    delegation = db_session.get(MCPDelegation, token.id)
    if transition == "client_revoked":
        client.revoked_at = datetime.now(timezone.utc)
    elif transition == "grant_missing":
        db_session.delete(delegation)
    elif transition == "resource_changed":
        delegation.resource = "https://another.test/api/v1/mcp"
    elif transition == "cap_changed":
        delegation.label_cap_json = {"enforced": False, "allowed_label_ids": []}
    else:
        delegated_command_settings.mcp_oauth_enabled = False
    db_session.commit()
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_authority(db_session, authority=authority)


def test_capture_rejects_mismatched_trusted_contexts(db_session, seed_users):
    user = seed_users["analyst"]
    authorization = authorization_context_for_user(db_session, user)
    access = data_access_context_for_authorization(db_session, authorization)
    with pytest.raises(ExportJobAccessDenied):
        capture_report_command_authority(
            db_session, authorization=authorization,
            data_access=replace(access, principal_id=seed_users["admin"].id),
            credential_kind="api_token", credential_id=uuid.uuid4(),
        )


def test_mcp_scope_requires_literal_credential_opt_in(db_session, seed_users, monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_enabled", True)
    _, authority, _ = _token_authority(db_session, seed_users["admin"], scopes=["*:*"])
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_authority(
            db_session, authority=authority, required_permissions=("read:mcp",),
        )


@pytest.mark.parametrize("setting", ["mcp_enabled", "mcp_report_commands_enabled"])
def test_mcp_command_disable_stops_previously_accepted_authority(
    db_session, seed_users, monkeypatch, setting,
):
    settings = get_settings()
    monkeypatch.setattr(settings, "mcp_enabled", True)
    monkeypatch.setattr(settings, "mcp_report_commands_enabled", True)
    _, authority, _ = _token_authority(
        db_session, seed_users["analyst"], scopes=["write:reports", "write:mcp"],
    )
    authority = authority.model_copy(update={
        "required_permissions": ("write:reports", "write:mcp"),
    })
    authorize_report_command_authority(db_session, authority=authority)
    monkeypatch.setattr(settings, setting, False)
    with pytest.raises(ExportJobAccessDenied):
        authorize_report_command_authority(db_session, authority=authority)
