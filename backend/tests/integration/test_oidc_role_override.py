import pytest
from app.models.oidc import OIDCProvider
from app.services.oidc_client import OIDCClaims
from app.services.oidc_identity import authenticate_oidc_identity


@pytest.fixture
def sso_user(db_session, seed_users):
    provider = OIDCProvider(
        name="Company SSO", issuer_url="https://idp.example.com", client_id="threatlens",
        public_base_url="https://threatlens.example.com", enabled=True,
        default_role="analyst", sync_roles_on_login=True, jit_provisioning_enabled=True,
        auto_approve_users=True,
    )
    db_session.add(provider)
    db_session.flush()
    claims = OIDCClaims(provider.issuer_url, "external", {"email": "external@example.com", "email_verified": True})
    account = authenticate_oidc_identity(db_session, provider, claims)
    db_session.commit()
    return provider, claims, account.user.id


def test_manual_base_role_survives_sso_and_release_resets_to_viewer(
    db_session, sso_user, client, auth_headers,
):
    provider, claims, user_id = sso_user
    route = f"/users/{user_id}"
    headers = auth_headers["admin"]
    original = client.get(route, headers=headers).json()
    assert original["role_managed_by"] == "oidc"
    assert original["role"] == "analyst"
    assert client.patch(route, headers=headers, json={"role": "viewer"}).status_code == 409
    manual = {"oidc_role_override": True, "role": "viewer"}
    assert client.patch(route, headers=headers, json=manual).status_code == 422
    manual["expected_security_version"] = original["security_version"]
    response = client.patch(route, headers=headers, json=manual)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["credentials_rotated"] and changed["oidc_role_override"]
    assert changed["role_managed_by"] == "local" and changed["role"] == "viewer"
    assert not changed["password_login_enabled"]
    assert client.patch(route, headers=headers, json={"password": "OtherPassword4!"}).status_code == 409
    assert authenticate_oidc_identity(db_session, provider, claims).user.role == "viewer"
    db_session.commit()
    release = {"role": "viewer", "oidc_role_override": False, "expected_security_version": original["security_version"]}
    assert client.patch(route, headers=headers, json=release).status_code == 409
    release["expected_security_version"] = changed["security_version"]
    assert client.patch(route, headers=headers, json={**release, "role": "admin"}).status_code == 422
    released = client.patch(route, headers=headers, json=release).json()
    assert released["role_managed_by"] == "oidc" and not released["oidc_role_override"]
    assert released["security_version"] > changed["security_version"]
    assert authenticate_oidc_identity(db_session, provider, claims).user.role == "analyst"


def test_manual_base_role_cannot_be_applied_to_local_or_self_or_by_nonadmin(
    client, seed_users, auth_headers, sso_user,
):
    params = {"role": "viewer", "expected_security_version": 0, "oidc_role_override": True}
    for target, actor, status in (
        (seed_users["admin"].id, "admin", 403),
        (seed_users["viewer"].id, "admin", 409),
        (sso_user[2], "analyst", 403),
    ):
        result = client.patch(f"/users/{target}", headers=auth_headers[actor], json=params)
        assert result.status_code == status


def test_explicit_same_role_override_still_transfers_control(db_session, sso_user, client, auth_headers):
    provider, claims, user_id = sso_user
    route = f"/users/{user_id}"
    headers = auth_headers["admin"]
    original = client.get(route, headers=headers).json()
    response = client.patch(route, headers=headers, json={
        "role": original["role"], "oidc_role_override": True,
        "expected_security_version": original["security_version"],
    })
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["credentials_rotated"] and changed["oidc_role_override"]
    assert changed["role_managed_by"] == "local"
    provider.default_role = "viewer"
    db_session.commit()
    assert authenticate_oidc_identity(db_session, provider, claims).user.role == "analyst"
