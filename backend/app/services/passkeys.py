"""WebAuthn verification for local accounts with user-verifying discoverable credentials."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import redis
import webauthn
from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from webauthn.helpers import (
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.core.config import get_settings
from app.models.passkey import UserPasskey
from app.models.user import User
from app.schemas.passkey import PasskeyAssertion, PasskeyEnrollment
from app.services import auth_rate_limit
from app.services.auth_sessions import lock_user_auth_state

LIMIT = 10
_TTL = 120
_COOKIE = "__Host-threatlens_passkey"


class InvalidPasskey(Exception):
    """Public verification failures share a generic response."""


def relying_party(request: Request) -> tuple[str, str]:
    settings = get_settings()
    if not settings.auth_passkeys_enabled:
        raise HTTPException(404, "Passkey sign-in is disabled.")
    parts = urlsplit(settings.public_app_url or "")
    host = parts.hostname
    if not host or parts.scheme != "https" or not settings.auth_cookie_secure:
        raise HTTPException(503, "Passkey configuration is incomplete.")
    origin = (
        "https://"
        + host
        + (f":{parts.port}" if parts.port and parts.port != 443 else "")
    )
    if request.method != "GET" and request.headers.getlist("origin") != [origin]:
        raise HTTPException(
            403, "Use the configured sign-in origin for passkey operations."
        )
    return host, origin


def _challenge_key(token: str, origin: str, binding: str) -> str:
    digest = hashlib.sha256(f"{token}|{origin}|{binding}".encode("utf-8")).hexdigest()
    return f"threatlens:passkey:challenge:{digest}"


def _limit(ip: str, phase: str) -> None:
    client = auth_rate_limit.redis_client
    ip_hash = hashlib.sha256(ip.encode()).hexdigest()
    rate_key = f"threatlens:passkey:rate:{phase}:{ip_hash}"
    try:
        with client.pipeline(transaction=True) as batch:
            batch.incr(rate_key)
            batch.expire(rate_key, 60, nx=True)
            count, _ = batch.execute()
        if count > get_settings().auth_login_ip_max_attempts:
            raise HTTPException(
                429,
                "Too many passkey requests. Wait one minute.",
                headers={"Retry-After": "60"},
            )
    except redis.RedisError as exc:
        raise HTTPException(
            503, "Passkey verification is temporarily unavailable."
        ) from exc


def _start(ip: str, response: Response, *, origin: str, binding: str) -> bytes:
    # Challenge and cookie are independent random values. Use an atomic IP counter
    # to bound anonymous challenge issuance. A missing challenge fails closed.
    client = auth_rate_limit.redis_client
    token = secrets.token_urlsafe(32)
    challenge = secrets.token_bytes(32)
    _limit(ip, "start")
    try:
        if not client.set(
            _challenge_key(token, origin, binding), challenge.hex(), ex=_TTL, nx=True
        ):
            raise HTTPException(503, "Please start passkey verification again.")
    except redis.RedisError as exc:
        raise HTTPException(
            503, "Passkey verification is temporarily unavailable."
        ) from exc
    response.set_cookie(
        _COOKIE,
        token,
        max_age=_TTL,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return challenge


def _consume(
    request: Request, response: Response, *, origin: str, binding: str
) -> bytes:
    token = request.cookies.get(_COOKIE)
    if not token or len(token) != 43 or not token.isascii():
        raise InvalidPasskey
    try:
        result = auth_rate_limit.redis_client.getdel(
            _challenge_key(token, origin, binding)
        )
    except redis.RedisError as exc:
        raise HTTPException(
            503, "Passkey verification is temporarily unavailable."
        ) from exc
    if not isinstance(result, str) or len(result) != 64:
        raise InvalidPasskey
    response.delete_cookie(
        _COOKIE, path="/", secure=True, httponly=True, samesite="strict"
    )
    try:
        challenge = bytes.fromhex(result)
    except ValueError as exc:
        raise InvalidPasskey from exc
    if len(challenge) != 32:
        raise InvalidPasskey
    return challenge


def inventory(db: Session, user_id: uuid.UUID) -> list[UserPasskey]:
    return list(
        db.scalars(
            select(UserPasskey)
            .where(UserPasskey.user_id == user_id)
            .order_by(UserPasskey.created_at, UserPasskey.id)
            .limit(LIMIT)
        )
    )


def _enrollment_keys(db: Session, user: User) -> list[UserPasskey]:
    keys = inventory(db, user.id)
    if len(keys) >= LIMIT:
        raise HTTPException(409, "Remove an existing passkey before adding another.")
    return keys


def remove_all_passkeys(db: Session, user_id: uuid.UUID) -> int:
    removed = db.scalars(
        delete(UserPasskey)
        .where(UserPasskey.user_id == user_id)
        .returning(UserPasskey.id)
    )
    return len(removed.all())


def _options_json(options_json: str) -> dict[str, Any]:
    value = json.loads(options_json)
    if not isinstance(value, dict):
        raise ValueError("Invalid passkey options")
    return value


def registration_options(
    db: Session,
    user: User,
    session_id: uuid.UUID,
    request: Request,
    response: Response,
    client_ip: str,
) -> dict[str, Any]:
    rp_id, origin = relying_party(request)
    keys = _enrollment_keys(db, user)
    options = webauthn.generate_registration_options(
        rp_id=rp_id,
        rp_name="ThreatLens",
        user_id=user.id.bytes,
        user_name=user.email,
        challenge=_start(
            client_ip, response, origin=origin, binding=f"register:{session_id}"
        ),
        timeout=_TTL * 1000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            require_resident_key=True,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=key.credential_id)
            for key in keys
            if key.rp_id == rp_id
        ],
    )
    return _options_json(webauthn.options_to_json(options))


def authentication_options(
    request: Request, response: Response, client_ip: str
) -> dict[str, Any]:
    rp_id, origin = relying_party(request)
    options = webauthn.generate_authentication_options(
        rp_id=rp_id,
        challenge=_start(client_ip, response, origin=origin, binding="login"),
        timeout=_TTL * 1000,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return _options_json(webauthn.options_to_json(options))


def _require_same_origin(raw_client_data: bytes) -> None:
    data = json.loads(raw_client_data)
    if (
        not isinstance(data, dict)
        or data.get("crossOrigin", False) is not False
        or "topOrigin" in data
    ):
        raise InvalidPasskey


def verify_registration(
    db: Session,
    user: User,
    session_id: uuid.UUID,
    payload: PasskeyEnrollment,
    request: Request,
    response: Response,
) -> UserPasskey:
    rp_id, origin = relying_party(request)
    _enrollment_keys(db, user)
    challenge = _consume(
        request, response, origin=origin, binding=f"register:{session_id}"
    )
    try:
        credential = parse_registration_credential_json(payload.credential.model_dump())
        _require_same_origin(credential.response.client_data_json)
        verified = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_origin=origin,
            expected_rp_id=rp_id,
            require_user_verification=True,
        )
    except Exception as exc:
        # Keep malformed client and authenticator data out of error details.
        raise InvalidPasskey from exc
    if (
        verified.credential_id != credential.raw_id
        or not 1 <= len(verified.credential_id) <= 1023
    ):
        raise InvalidPasskey
    return UserPasskey(
        user_id=user.id,
        label=payload.label,
        rp_id=rp_id,
        public_key=verified.credential_public_key,
        credential_id=verified.credential_id,
        sign_count=verified.sign_count,
        backup_eligible=verified.credential_device_type
        == CredentialDeviceType.MULTI_DEVICE,
    )


def authenticate(
    db: Session,
    payload: PasskeyAssertion,
    request: Request,
    response: Response,
    client_ip: str,
) -> User:
    rp_id, origin = relying_party(request)
    _limit(client_ip, "login")
    challenge = _consume(request, response, origin=origin, binding="login")
    try:
        assertion = parse_authentication_credential_json(payload.model_dump())
        _require_same_origin(assertion.response.client_data_json)
        user_id = uuid.UUID(bytes=assertion.response.user_handle or b"")
    except Exception as exc:
        raise InvalidPasskey from exc
    # Do not let an arbitrary user handle take a write lock on an account.
    credential = (
        UserPasskey.credential_id == assertion.raw_id,
        UserPasskey.user_id == user_id,
        UserPasskey.rp_id == rp_id,
    )
    if db.scalar(select(UserPasskey.id).where(*credential)) is None:
        raise InvalidPasskey
    # All passkey additions, revocations and counter updates serialize on the
    # owner before the credential, matching account recovery and access updates.
    user = lock_user_auth_state(db, user_id)
    if (
        user is None
        or not user.is_active
        or not user.is_approved
        or not user.password_login_enabled
        or user.provisioning_source != "local"
    ):
        raise InvalidPasskey
    key = db.scalar(
        select(UserPasskey)
        .where(*credential)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if key is None:
        raise InvalidPasskey
    try:
        verified = webauthn.verify_authentication_response(
            credential=assertion,
            expected_challenge=challenge,
            expected_origin=origin,
            expected_rp_id=rp_id,
            require_user_verification=True,
            credential_public_key=key.public_key,
            credential_current_sign_count=key.sign_count,
        )
    except Exception as exc:
        raise InvalidPasskey from exc
    if key.backup_eligible != (
        verified.credential_device_type == CredentialDeviceType.MULTI_DEVICE
    ):
        raise InvalidPasskey
    key.sign_count = verified.new_sign_count
    key.last_used_at = datetime.now(timezone.utc)
    return user
