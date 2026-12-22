"""Public discoverable passkey login and owner-only local account registration."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, resolve_client_ip
from app.api.routes.auth import finish_local_sign_in
from app.api.routes.auth_security import (
    _lock_local_mfa_account,
    _raise_sensitive_mfa_error,
)
from app.core.security import clear_auth_cookies
from app.db.session import get_db
from app.models.passkey import UserPasskey
from app.models.user import User
from app.schemas.auth import TokenResponse
from app.schemas.passkey import (
    PasskeyAssertion,
    PasskeyEnrollment,
    PasskeyInventory,
    PasskeyProof,
    PasskeySummary,
)
from app.services import passkeys
from app.services.audit import record_audit
from app.services.auth_rate_limit import check_login_throttle
from app.services.local_mfa import MFAError, mfa_status
from app.services.mfa_action_verification import verify_sensitive_mfa_code
from app.services.password_verification import verify_current_password_or_raise
from app.services.user_access import revoke_user_credentials_with_counts

router = APIRouter(prefix="/auth", tags=["auth", "security"])


def _require_proof(
    db: Session, user: User, request: Request, payload: PasskeyProof, action: str
) -> None:
    ip = resolve_client_ip(request)
    verify_current_password_or_raise(
        user=user, candidate_password=payload.current_password, client_ip=ip
    )
    if mfa_status(db, user_id=user.id)[0]:
        if not payload.code:
            raise HTTPException(400, "Provide your current authenticator code.")
        try:
            verify_sensitive_mfa_code(
                db,
                user=user,
                code=payload.code,
                client_ip=ip,
                allow_recovery_code=False,
            )
        except MFAError as exc:
            _raise_sensitive_mfa_error(db, user=user, action=action, exc=exc)


@router.post("/passkeys/login/options")
def begin_passkey_login(request: Request, response: Response) -> dict[str, Any]:
    return passkeys.authentication_options(
        request, response, resolve_client_ip(request)
    )


@router.post(
    "/passkeys/login", response_model=TokenResponse, response_model_exclude_none=True
)
def complete_passkey_login(
    payload: PasskeyAssertion,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    ip = resolve_client_ip(request)
    try:
        user = passkeys.authenticate(db, payload, request, response, ip)
    except passkeys.InvalidPasskey as exc:
        record_audit(
            db,
            actor_user_id=None,
            actor_principal_type="anonymous",
            source_ip=ip,
            action="auth.passkey.login",
            resource_type="user",
            success=False,
        )
        db.commit()
        raise HTTPException(
            401, "Could not verify this passkey. Start sign-in again."
        ) from exc
    throttle = check_login_throttle(user.email, ip)
    if throttle.blocked:
        raise HTTPException(429, "Too many sign-in attempts. Try again later.")
    return finish_local_sign_in(
        db, user, request, response, throttle.failure_version, factor="passkey"
    )


@router.get("/security/passkeys", response_model=PasskeyInventory)
def list_passkeys(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PasskeyInventory:
    passkeys.relying_party(request)
    user, _ = _lock_local_mfa_account(request, db, user)
    return PasskeyInventory(
        keys=[
            PasskeySummary.model_validate(key)
            for key in passkeys.inventory(db, user.id)
        ],
        mfa_required=mfa_status(db, user_id=user.id)[0],
        limit=passkeys.LIMIT,
    )


@router.post("/security/passkeys/enroll/options")
def begin_passkey_enrollment(
    payload: PasskeyProof,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    passkeys.relying_party(request)
    user, session = _lock_local_mfa_account(request, db, user)
    _require_proof(db, user, request, payload, "auth.passkey.add")
    options = passkeys.registration_options(
        db, user, session.id, request, response, resolve_client_ip(request)
    )
    # Commit any consumed TOTP step before returning the browser-bound cookie.
    db.commit()
    return options


@router.post("/security/passkeys/enroll", response_model=PasskeySummary)
def complete_passkey_enrollment(
    payload: PasskeyEnrollment,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PasskeySummary:
    user, session = _lock_local_mfa_account(request, db, user)
    try:
        key = passkeys.verify_registration(
            db, user, session.id, payload, request, response
        )
    except passkeys.InvalidPasskey as exc:
        raise HTTPException(
            400, "Could not verify this registration. Start again."
        ) from exc
    db.add(key)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "That passkey could not be registered.") from exc
    record_audit(
        db,
        actor_user_id=user.id,
        source_ip=resolve_client_ip(request),
        action="auth.passkey.add",
        resource_type="user",
        resource_id=str(user.id),
        metadata={"passkey_id": str(key.id)},
    )
    result = PasskeySummary.model_validate(key)
    db.commit()
    return result


@router.delete("/security/passkeys/{key_id}", status_code=204)
def remove_passkey(
    key_id: uuid.UUID,
    payload: PasskeyProof,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    passkeys.relying_party(request)
    user, _ = _lock_local_mfa_account(request, db, user)
    _require_proof(db, user, request, payload, "auth.passkey.remove")
    removed = db.execute(
        delete(UserPasskey).where(
            UserPasskey.user_id == user.id,
            UserPasskey.id == key_id,
        )
    ).rowcount
    if not removed:
        raise HTTPException(404, "Passkey not found.")
    revoked = revoke_user_credentials_with_counts(db, user, reason="passkey_removed")
    record_audit(
        db,
        actor_user_id=user.id,
        source_ip=resolve_client_ip(request),
        action="auth.passkey.remove",
        resource_type="user",
        resource_id=str(user.id),
        metadata={
            "passkey_id": str(key_id),
            "revoked_api_tokens": revoked.api_tokens,
            "revoked_auth_sessions": revoked.auth_sessions,
        },
    )
    db.commit()
    clear_auth_cookies(response)
