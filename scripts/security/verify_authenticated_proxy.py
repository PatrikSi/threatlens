#!/usr/bin/env python3
"""Verify private HTTP/session/role boundaries through a disposable web proxy.

Only numeric loopback origins are accepted. This creates synthetic analyst and
viewer accounts, disables them on exit, and never enables AI or external tools.
Run only against an owned disposable fixture, never a user's existing stack.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import secrets
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)


class ProbeFailure(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def loopback_origin(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
        raise ValueError("An HTTP numeric loopback origin without credentials/path is required")
    if not ipaddress.ip_address(parsed.hostname).is_loopback or parsed.port is None:
        raise ValueError("A numeric loopback address and explicit disposable port are required")
    return value.rstrip("/")


class Browser:
    def __init__(self, origin: str):
        self.origin = origin
        self.cookies = CookieJar()
        self.opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(self.cookies), NoRedirect())
        self.csrf = None

    def request(self, path: str, *, payload: dict | None = None, method: str = "GET",
                csrf: bool = True, headers: dict | None = None):
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        if csrf and self.csrf:
            request_headers["X-CSRF-Token"] = self.csrf
        body = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.origin + "/api/v1" + path, data=body, method=method, headers=request_headers)
        try:
            response = self.opener.open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            wire = response.read(1_048_577)
            if len(wire) > 1_048_576:
                raise ProbeFailure("Response exceeded the fixture byte budget")
            if response.headers.get_all("Cache-Control") != ["no-store"]:
                raise ProbeFailure("Private API response did not have a canonical no-store policy")
            try:
                data = json.loads(wire) if wire else None
            except ValueError:
                data = None
            return response.status, response.headers, data


def verify(origin: str, email: str, password: str, output: Path) -> None:
    origin = loopback_origin(origin)
    cases = []
    created = []
    admin = Browser(origin)
    cleanup_errors = []
    passed = False

    def check(name: str, browser: Browser, path: str, expected: int | set[int], **kwargs):
        status, headers, data = browser.request(path, **kwargs)
        allowed = {expected} if isinstance(expected, int) else expected
        cases.append({"case": name, "status": status, "expected_statuses": sorted(allowed),
                      "passed": status in allowed, "cache_control": "no-store"})
        if status not in allowed:
            raise ProbeFailure(f"{name} returned HTTP {status}; expected {sorted(allowed)}")
        return headers, data

    def login(name: str, browser: Browser, account_email: str, account_password: str):
        headers, data = check(name, browser, "/auth/login", 200, method="POST",
                              payload={"email": account_email, "password": account_password})
        if not isinstance(data, dict) or data.get("token_type") != "session_cookie":
            raise ProbeFailure("Fixture login did not establish a browser session")
        browser.csrf = data.get("csrf_token")
        if not browser.csrf or not any(cookie.name == "threatlens_session" and cookie.has_nonstandard_attr("HttpOnly")
                                       for cookie in browser.cookies):
            raise ProbeFailure("Session cookie or CSRF token is missing its expected protection")
        if not any("HttpOnly" in value for value in headers.get_all("Set-Cookie", [])):
            raise ProbeFailure("Session cookie wire attributes were not preserved through the proxy")

    try:
        unauthenticated = Browser(origin)
        for path, name in (("/items", "items"), ("/reports/library", "reports"),
                           ("/research/sessions", "research")):
            check(f"anonymous-{name}-denied", unauthenticated, path, {401, 403})
        check("anonymous-conditional-denied", unauthenticated, "/items", {401, 403},
              headers={"If-None-Match": '"synthetic-private-validator"'})
        login("admin-cookie-login", admin, email, password)
        check("admin-directory", admin, "/users", 200)
        check("csrf-missing-denied", admin, "/auth/logout", 403, method="POST", payload={}, csrf=False)
        check("csrf-wrong-denied", admin, "/auth/logout", 403, method="POST", payload={}, csrf=False,
              headers={"X-CSRF-Token": "synthetic-wrong-token"})
        check("validation-error-private", admin, "/items?page_size=not-a-number", 422)
        check("missing-route-private", admin, "/synthetic-missing-route", 404)

        actors = {}
        for role in ("analyst", "viewer"):
            account_email = f"security-{role}-{secrets.token_hex(6)}@example.com"
            account_password = secrets.token_urlsafe(32)
            _, account = check(f"create-{role}", admin, "/users", 201, method="POST", payload={
                "email": account_email, "password": account_password, "role": role,
                "is_active": True, "is_approved": True,
            })
            if not isinstance(account, dict) or not account.get("id"):
                raise ProbeFailure("Fixture user creation returned no identity")
            created.append(account["id"])
            browser = Browser(origin)
            login(f"{role}-cookie-login", browser, account_email, account_password)
            _, me = check(f"{role}-self-read", browser, "/auth/me", 200)
            if not isinstance(me, dict) or me.get("id") != account["id"] or me.get("role") != role:
                raise ProbeFailure("Session identity crossed an actor boundary")
            for path, name in (("/items", "items"), ("/reports/library", "reports"),
                               ("/research/sessions", "research")):
                check(f"{role}-{name}-read", browser, path, 200)
            check(f"{role}-admin-directory-denied", browser, "/users", 403)
            actors[role] = (browser, account, account_email, account_password)

        viewer, account, _, _ = actors["viewer"]
        check("viewer-user-create-denied", viewer, "/users", 403, method="POST", payload={
            "email": f"security-denied-{secrets.token_hex(6)}@example.com",
            "password": secrets.token_urlsafe(32), "role": "admin",
        })
        check("withdraw-viewer-access", admin, f"/users/{account['id']}", 200, method="PATCH", payload={
            "is_active": False, "expected_security_version": account["security_version"],
        })
        check("withdrawn-session-denied", viewer, "/auth/me", {401, 403})
        check("withdrawn-conditional-report-denied", viewer, "/reports/library", {401, 403},
              headers={"If-None-Match": '"synthetic-private-validator"'})
        viewer.cookies.clear()
        viewer.csrf = None
        _, analyst_account, analyst_email, analyst_password = actors["analyst"]
        login("same-client-new-principal", viewer, analyst_email, analyst_password)
        _, me = check("new-principal-self-read", viewer, "/auth/me", 200)
        if not isinstance(me, dict) or me.get("id") != analyst_account["id"]:
            raise ProbeFailure("New login reused the previous principal")
        check("new-principal-logout", viewer, "/auth/logout", {200, 204}, method="POST", payload={})
        check("logged-out-session-denied", viewer, "/auth/me", {401, 403})
        passed = True
    finally:
        for user_id in created:
            try:
                status, _, _ = admin.request(f"/users/{user_id}", method="PATCH", payload={"is_active": False})
                if status != 200:
                    cleanup_errors.append("synthetic-account-disable-failed")
            except (OSError, ValueError, ProbeFailure):
                cleanup_errors.append("synthetic-account-disable-unavailable")
        try:
            if admin.csrf:
                admin.request("/auth/logout", method="POST", payload={})
        except (OSError, ValueError, ProbeFailure):
            cleanup_errors.append("admin-session-logout-unavailable")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({
            "schema_version": 1, "passed": passed and not cleanup_errors,
            "cases": cases, "cleanup_errors": cleanup_errors,
            "scope": "Synthetic HTTP actor/session/cache-policy checks through the web proxy.",
            "qualification": "Does not establish browser cache behavior, penetration-test coverage or production qualification.",
        }, indent=2) + "\n")
        if cleanup_errors and passed:
            raise ProbeFailure("Synthetic account/session cleanup did not complete")
    print(f"Authenticated proxy security matrix: {len(cases)} cases passed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--disposable-fixture", action="store_true", required=True)
    args = parser.parse_args()
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if not email or not password:
        parser.error("Set ADMIN_EMAIL and ADMIN_PASSWORD for the owned disposable fixture")
    try:
        verify(args.base_url, email, password, args.output)
    except (OSError, ValueError, ProbeFailure) as error:
        parser.exit(1, f"Authenticated proxy check failed: {type(error).__name__}; response bodies withheld\n")


if __name__ == "__main__":
    main()
