"""Exercise the real WebAuthn library with generated, synthetic P-256 credentials."""

import hashlib
import json
import secrets

import cbor2
import pyotp
import pytest
import redis
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from webauthn.helpers import bytes_to_base64url as encode

from app.core.config import Settings, get_settings
from app.models.audit_log import AuditLog
from app.models.passkey import UserPasskey
from app.services import auth_rate_limit

RP = "localhost"
ORIGIN = "https://localhost:7443"
LOGIN = "/auth/passkeys/login"
KEYS = "/auth/security/passkeys"
ENROLL = KEYS + "/enroll"
COOKIE = "__Host-threatlens_passkey"
PASSWORD = "AdminPass123!"


@pytest.fixture
def browser(client, monkeypatch, test_redis_url):
    if not test_redis_url:
        pytest.skip(
            "Passkey tests require disposable Redis for atomic challenge consumption"
        )
    monkeypatch.setenv("AUTH_PASSKEYS_ENABLED", "true")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("PUBLIC_APP_URL", ORIGIN)
    get_settings.cache_clear()
    client.base_url = ORIGIN
    client.headers["origin"] = ORIGIN
    return client


def _login(browser):
    response = browser.post(
        "/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    browser.headers["x-csrf-token"] = response.json()["csrf_token"]


class Authenticator:
    def __init__(self, owner):
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = secrets.token_bytes(32)
        self.owner = owner

    def _client(self, action, challenge, extra=None):
        data = {
            "type": f"webauthn.{action}",
            "challenge": challenge,
            "origin": ORIGIN,
            "crossOrigin": False,
        }
        return json.dumps({**data, **(extra or {})}).encode()

    def _payload(self, data, **values):
        identifier = encode(self.credential_id)
        return {
            "id": identifier,
            "rawId": identifier,
            "type": "public-key",
            "response": {"clientDataJSON": encode(data), **values},
        }

    def enroll(self, challenge, *, flags=0x45):
        data = self._client("create", challenge)
        pub = self.private.public_key().public_numbers()
        public = cbor2.dumps(
            {1: 2, 3: -7, -1: 1, -2: pub.x.to_bytes(32), -3: pub.y.to_bytes(32)}
        )
        auth_data = (
            hashlib.sha256(RP.encode()).digest()
            + bytes([flags])
            + bytes(4 + 16)
            + len(self.credential_id).to_bytes(2)
            + self.credential_id
            + public
        )
        obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {
            "label": "Personal phone",
            "credential": self._payload(data, attestationObject=encode(obj)),
        }

    def sign(self, challenge, *, extra=None, rp=RP, flags=0x05, counter=1):
        data = self._client("get", challenge, extra)
        auth_data = (
            hashlib.sha256(rp.encode()).digest() + bytes([flags]) + counter.to_bytes(4)
        )
        signed = auth_data + hashlib.sha256(data).digest()
        signature = self.private.sign(signed, ec.ECDSA(hashes.SHA256()))
        return self._payload(
            data,
            userHandle=encode(self.owner.bytes),
            authenticatorData=encode(auth_data),
            signature=encode(signature),
        )


def _challenge(browser, path=LOGIN):
    response = browser.post(
        path + "/options",
        json={"current_password": PASSWORD} if path == ENROLL else None,
    )
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "Secure" in response.headers["set-cookie"]
    options = response.json()
    if path == LOGIN:
        assert options["userVerification"] == "required"
        assert not options.get("allowCredentials")
    else:
        assert options["authenticatorSelection"]["residentKey"] == "required"
        assert options["authenticatorSelection"]["userVerification"] == "required"
    return options["challenge"]


@pytest.fixture
def registered(browser, seed_users):
    _login(browser)
    device = Authenticator(seed_users["admin"].id)
    assert browser.get("/auth/me").json()["authentication"]["passkeys_enabled"]
    response = browser.post(ENROLL, json=device.enroll(_challenge(browser, ENROLL)))
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["label"] == "Personal phone"
    assert browser.get(KEYS).json()["keys"] == [summary]
    assert set(summary) == {"label", "id", "rp_id", "created_at", "last_used_at"}
    browser.cookies.clear()
    return device, summary["id"]


def test_sign_in_and_revoke(browser, registered, db_session):
    device, key_id = registered
    assert browser.get("/auth/registration-settings").json()["passkeys_enabled"]
    payload = device.sign(_challenge(browser))
    token = browser.cookies[COOKIE]
    result = browser.post(LOGIN, json=payload)
    assert result.status_code == 200, result.text
    assert browser.get("/auth/me").json()["id"] == str(device.owner)
    assert browser.get(KEYS).json()["keys"][0]["last_used_at"]
    browser.headers["x-csrf-token"] = result.json()["csrf_token"]
    # Replaying even a saved cookie cannot restore a consumed challenge.
    browser.cookies.set(COOKIE, token, domain="localhost.local", path="/")
    assert browser.post(LOGIN, json=payload).status_code == 401
    assert (
        browser.post(
            LOGIN, json=device.sign(_challenge(browser), counter=1)
        ).status_code
        == 401
    )
    assert (
        browser.request(
            "DELETE", KEYS + "/" + key_id, json={"current_password": "wrong"}
        ).status_code
        == 400
    )
    assert (
        browser.request(
            "DELETE", KEYS + "/" + key_id, json={"current_password": PASSWORD}
        ).status_code
        == 204
    )
    assert browser.get("/auth/me").status_code == 401
    assert (
        browser.post(
            LOGIN, json=device.sign(_challenge(browser), counter=2)
        ).status_code
        == 401
    )
    assert not db_session.scalar(select(UserPasskey))
    records = list(
        db_session.scalars(
            select(AuditLog).where(AuditLog.action.like("auth.passkey.%"))
        )
    )
    assert {row.action for row in records} == {
        "auth.passkey.add",
        "auth.passkey.remove",
        "auth.passkey.login",
    }
    assert all(
        encode(device.credential_id) not in str(row.metadata_json) for row in records
    )


def test_failed_registration_and_cross_session(browser, auth_headers, seed_users):
    assert browser.get(KEYS, headers=auth_headers["admin"]).status_code == 403
    _login(browser)
    device = Authenticator(seed_users["admin"].id)
    initial = _challenge(browser, ENROLL)
    _login(browser)
    assert browser.post(ENROLL, json=device.enroll(initial)).status_code == 400
    assert (
        browser.post(
            ENROLL, json=device.enroll(_challenge(browser, ENROLL), flags=0x41)
        ).status_code
        == 400
    )
    assert (
        browser.post(
            ENROLL + "/options", json={"current_password": "wrong"}
        ).status_code
        == 400
    )
    assert browser.get(KEYS).json()["keys"] == []
    browser.headers.pop("x-csrf-token")
    assert (
        browser.post(
            ENROLL + "/options", json={"current_password": PASSWORD}
        ).status_code
        == 403
    )


def test_discoverable_assertion_rules(browser, registered, seed_users):
    device, _ = registered
    for changes in (
        {"flags": 0x01},
        {"flags": 0x04},
        {"flags": 0x0D},
        {"rp": "example.com"},
        {"extra": {"origin": "https://localhost"}},
        {"extra": {"crossOrigin": True}},
        {"extra": {"challenge": encode(bytes(32))}},
    ):
        result = browser.post(LOGIN, json=device.sign(_challenge(browser), **changes))
        assert result.status_code == 401, result.text
    payload = device.sign(_challenge(browser))
    payload["response"]["userHandle"] = encode(seed_users["analyst"].id.bytes)
    assert browser.post(LOGIN, json=payload).status_code == 401
    device.private = ec.generate_private_key(ec.SECP256R1())
    assert browser.post(LOGIN, json=device.sign(_challenge(browser))).status_code == 401
    assert browser.get("/auth/me").status_code == 401


def test_disabled_and_recovered_accounts(
    browser, registered, seed_users, db_session, auth_headers
):
    device, _ = registered
    user = seed_users["admin"]
    for field in ("is_active", "is_approved", "password_login_enabled"):
        setattr(user, field, False)
        db_session.commit()
        assert (
            browser.post(LOGIN, json=device.sign(_challenge(browser))).status_code
            == 401
        )
        setattr(user, field, True)
    user.provisioning_source = "oidc"
    db_session.commit()
    assert browser.post(LOGIN, json=device.sign(_challenge(browser))).status_code == 401
    user.provisioning_source = "local"
    db_session.commit()
    result = browser.patch(
        f"/users/{user.id}",
        json={"password": "Replacement12!"},
        headers=auth_headers["admin"],
    )
    assert result.status_code == 200, result.text
    assert not db_session.scalar(select(UserPasskey))


def test_passkey_preserves_totp_challenge(browser, registered):
    device, _ = registered
    _login(browser)
    secret = browser.post(
        "/auth/security/mfa/enroll", json={"current_password": PASSWORD}
    ).json()["secret"]
    result = browser.post(
        "/auth/security/mfa/confirm", json={"code": pyotp.TOTP(secret).now()}
    )
    assert result.status_code == 200
    browser.headers["x-csrf-token"] = browser.cookies["threatlens_csrf"]
    result = browser.post(ENROLL + "/options", json={"current_password": PASSWORD})
    assert result.status_code == 400
    browser.cookies.clear()
    result = browser.post(LOGIN, json=device.sign(_challenge(browser)))
    assert result.status_code == 200 and result.json()["mfa_required"] is True
    assert browser.get("/auth/me").status_code == 401


def test_origin_and_challenge_service_fail_closed(browser, monkeypatch):
    assert (
        browser.post(
            LOGIN + "/options", headers={"origin": "https://other.example.com"}
        ).status_code
        == 403
    )

    def unavailable(**kwargs):
        raise redis.ConnectionError("synthetic Redis failure")

    monkeypatch.setattr(auth_rate_limit.redis_client, "pipeline", unavailable)
    assert browser.post(LOGIN + "/options").status_code == 503


def test_disabled_by_default(client):
    assert client.post(LOGIN + "/options").status_code == 404


@pytest.mark.parametrize(
    "changes",
    [
        {"public_app_url": "http://localhost"},
        {"auth_cookie_secure": False},
        {"auth_require_csrf": False},
        {"public_app_url": "https://localhost/path"},
        {"public_app_url": "https://127.0.0.1"},
        {"public_app_url": None},
        {"auth_cookie_name": COOKIE},
    ],
)
def test_passkey_config_rejects_unsafe_settings(changes):
    fields = {
        "auth_passkeys_enabled": True,
        "public_app_url": ORIGIN,
        "auth_cookie_secure": True,
    }
    with pytest.raises(ValueError):
        Settings(**{**fields, **changes})


def test_disallowed_owner_and_password_recovery(browser, registered, db_session):
    device, key_id = registered
    response = browser.post(
        "/auth/login",
        json={"email": "viewer@example.com", "password": "ViewerPass123!"},
    )
    browser.headers["x-csrf-token"] = response.json()["csrf_token"]
    assert browser.get(KEYS).json()["keys"] == []
    result = browser.request(
        "DELETE", KEYS + "/" + key_id, json={"current_password": "ViewerPass123!"}
    )
    assert result.status_code == 404
    assert db_session.scalar(select(UserPasskey)).user_id == device.owner
    _login(browser)
    password = {"current_password": PASSWORD, "new_password": "DifferentPassword3!"}
    assert browser.post("/auth/change-password", json=password).status_code == 200
    assert not db_session.scalar(select(UserPasskey))


def test_missing_or_expired_challenge_and_bound_issuance(browser, registered):
    device, _ = registered
    response = device.sign(_challenge(browser))
    client = auth_rate_limit.redis_client
    # The short challenge lease expired before the authenticator returned.
    for key in client.scan_iter(match="threatlens:passkey:challenge:*"):
        client.delete(key)
    assert browser.post(LOGIN, json=response).status_code == 401
    for key in client.scan_iter(match="threatlens:passkey:rate:start:*"):
        client.set(key, 1_000_000, ex=60)
    assert browser.post(LOGIN + "/options").status_code == 429


def test_directory_reports_registration_without_device_details(browser, registered, auth_headers, monkeypatch):
    device, key_id = registered
    headers = auth_headers["admin"]
    _login(browser)
    second = Authenticator(device.owner)
    response = browser.post(ENROLL, json=second.enroll(_challenge(browser, ENROLL)))
    assert response.status_code == 200
    browser.cookies.clear()

    # Turning the feature off hides the sign-in flow but retains registrations.
    monkeypatch.setenv("AUTH_PASSKEYS_ENABLED", "false")
    get_settings.cache_clear()
    assert browser.post(LOGIN + "/options").status_code == 404
    listed = browser.get("/users/directory", params={"q": "passkey"}, headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    [owner] = listed.json()["users"]
    assert owner["id"] == str(device.owner)
    assert owner["authentication_methods"] == ["password", "passkey"]
    assert owner["mfa_enabled"] is False
    for private_value in (key_id, "Personal phone", encode(device.credential_id), encode(second.credential_id)):
        assert private_value not in listed.text
    assert browser.get(f"/users/{device.owner}", headers=headers).json()["authentication_methods"] == [
        "password", "passkey",
    ]

    result = browser.patch(
        f"/users/{device.owner}", json={"password": "Replacement12!"}, headers=headers,
    )
    assert result.status_code == 200
    assert result.json()["authentication_methods"] == ["password"]
