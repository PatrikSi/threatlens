"""Deployment isolation applies before credentials, networking and replay."""
from dataclasses import replace
import json
import socket
import time

import httpcore
import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.connector_origins import http_connector_allowed, smtp_connector_allowed
from app.schemas.notification import NotificationWebhookWrite
from app.services import notification_webhook_http, research_mcp_client, safe_fetch, smtp_integration, smtp_transport
from app.services.ai_provider_client import AIIntegrationError, call_ai_json
from app.services.integration_storage import build_active_smtp_settings
from app.services.notification_webhook_validation import validate_notification_target_url, validate_notification_webhook_payload
from tests.unit.test_ai_provider_client import _active_settings
from tests.unit.test_smtp_integration import _configured_smtp_instance


def _configure(monkeypatch, rules):
    monkeypatch.setenv("OUTBOUND_CONNECTOR_ORIGINS_JSON", json.dumps(rules))
    get_settings.cache_clear()
    return get_settings().outbound_connector_origins_json


@pytest.mark.parametrize("value", [
    " ", "[]", "false", "null", '{"ai": [], "ai": ["https://model.example"]}',
    '{"ai": "https://model.example"}', '{"unknown": []}', '{"ai": [42]}',
    '{"smtp": ["smtp://mail.example:25"]}', '{"smtp": ["smtps://mail.example"]}',
    '{"research_mcp": ["http://tools.example"]}',
])
def test_invalid_or_duplicate_keys_fail_closed(value):
    with pytest.raises(ValidationError, match="OUTBOUND_CONNECTOR_ORIGINS_JSON"):
        Settings(outbound_connector_origins_json=value)


@pytest.mark.parametrize("origin", [
    "https://*", "https://*.example", "https://user:pass@ai.example",
    "https://@model.example", "https://model.example:0", "https://model.example:",
    "https://model.example:99999", "https://model.example?", "https://model.example/path",
    "https://model.example#fragment", "https://model.example/", "https://model.example.",
    "https://%61.example", "https://model.example:0443", "https://[::1]unused",
    "https://127.1", "https://model.example\n", "https://169.254.10.8",
    "https://[::ffff:169.254.12.3]", "https://[fe80::100%eth0]",
])
def test_origins_cannot_be_ambiguous_or_include_credentials(origin):
    with pytest.raises(ValidationError) as error:
        Settings(outbound_connector_origins_json=json.dumps({"ai": [origin]}))
    assert "pass@" not in str(error.value)


def test_blank_is_compatible_and_empty_object_denies_all(monkeypatch):
    assert Settings(outbound_connector_origins_json="").outbound_connector_origins_json is None
    rules = _configure(monkeypatch, {})
    assert rules == frozenset()
    for kind in ("ai", "webhook", "research_mcp"):
        assert not http_connector_allowed(rules, kind, "https://peer.example")
    assert not smtp_connector_allowed(rules, host="peer.example", security="ssl_tls", port=465)


def test_families_hosts_schemes_and_ports_are_independent(monkeypatch):
    rules = _configure(monkeypatch, {
        "ai": ["https://Model.Example:443", "http://[::1]:11434"],
        "webhook": ["https://deliver.example:8443"],
        "smtp": ["starttls://mail.example:587", "smtps://mail.example:465"],
    })
    assert http_connector_allowed(rules, "ai", "https://model.example/v1/chat/completions")
    assert http_connector_allowed(rules, "ai", "http://[::1]:11434/v1")
    assert http_connector_allowed(rules, "webhook", "https://deliver.example:8443/path?q=1")
    for url in [
        "https://model.example.invalid", "https://model.example:444/",
        "https://model.example@other.example", "https://other.example@model.example",
        "http://model.example", "https://model.example%2fother.example", "https://model.example\\@other.example",
    ]:
        assert not http_connector_allowed(rules, "ai", url)
    assert not http_connector_allowed(rules, "research_mcp", "https://model.example")
    assert not http_connector_allowed(rules, "webhook", "https://model.example")
    assert smtp_connector_allowed(rules, host="MAIL.example", port=587, security="starttls")
    assert smtp_connector_allowed(rules, host="mail.example", port=465, security="ssl_tls")
    assert not smtp_connector_allowed(rules, host="mail.example", port=465, security="none")
    assert not smtp_connector_allowed(rules, host="mail.example", port=465, security="starttls")


def _forbidden(*args, **kwargs):
    pytest.fail("No network resolution, credential or transport call is authorized")


def test_ai_blocks_denied_policy_before_http_and_keeps_prompt_private(monkeypatch):
    _configure(monkeypatch, {"webhook": ["http://localhost:11434"]})
    with pytest.raises(AIIntegrationError) as error:
        call_ai_json(
            _active_settings(), messages=[{"role": "user", "content": "synthetic input"}],
            client_factory=_forbidden,
        )
    assert error.value.provider_io_outcome == "not_sent"
    assert not error.value.retryable
    assert error.value.failure_category == "destination_denied"
    assert error.value.request_payload is None


def _send(client):
    return notification_webhook_http.send_request_with_redirects(
        client, method="POST", url="https://notify.example/start", headers={},
        params=[], json_body={"key": "value"}, form_body=None, raw_body=None,
    )


def test_deny_webhook_before_dns_secret_or_delivery_marker(monkeypatch):
    _configure(monkeypatch, {"ai": ["https://notify.example"]})
    monkeypatch.setattr(notification_webhook_http, "ensure_runtime_fetchable_url", _forbidden)
    monkeypatch.setattr(notification_webhook_http, "_mark_notification_external_io_started", _forbidden)
    with pytest.raises(ValueError, match="destination policy"):
        validate_notification_target_url("https://notify.example/start")
    with notification_webhook_http.notification_request_credentials(_forbidden):
        with httpx.Client(transport=httpx.MockTransport(_forbidden)) as client:
            with pytest.raises(ValueError, match="destination policy"):
                _send(client)


def test_revoking_a_webhook_destination_still_allows_disabling_it(monkeypatch):
    _configure(monkeypatch, {})
    payload = NotificationWebhookWrite(name="Test", url_template="https://notify.example/path")
    with pytest.raises(ValueError, match="destination policy"):
        validate_notification_webhook_payload(payload, set())
    payload.enabled = False
    validate_notification_webhook_payload(payload, set())
    with pytest.raises(ValueError, match="destination policy"):
        validate_notification_target_url(payload.url_template)


@pytest.mark.parametrize("change", ["userinfo", "second-approved-host", "policy-removed"])
def test_webhook_redirect_cannot_expand_authority(monkeypatch, change):
    _configure(monkeypatch, {"webhook": ["https://notify.example", "https://other.example"]})
    monkeypatch.setattr(notification_webhook_http, "ensure_runtime_fetchable_url", lambda *a, **k: None)
    prepared = []

    def serve(_request):
        if change == "policy-removed":
            _configure(monkeypatch, {})
        return httpx.Response(307, headers={"location": {
            "userinfo": "https://user:pass@notify.example/next",
            "second-approved-host": "https://other.example/next",
            "policy-removed": "/next",
        }[change]})

    with notification_webhook_http.notification_request_credentials(prepared.append):
        with httpx.Client(transport=httpx.MockTransport(serve)) as client:
            with pytest.raises(safe_fetch.RedirectError):
                _send(client)
    assert len(prepared) == 1


def test_research_checks_every_rpc_before_dns(monkeypatch):
    _configure(monkeypatch, {})
    monkeypatch.setattr(research_mcp_client, "ensure_runtime_fetchable_url", _forbidden)
    with research_mcp_client.research_mcp_connection(endpoint="https://tools.example/mcp") as client:
        with pytest.raises(research_mcp_client.ResearchMCPError, match="destination policy"):
            client.list_tools()


@pytest.mark.parametrize("kind", ["webhook", "research_mcp", "ai"])
def test_transport_rechecks_normalized_request_even_when_bypassing_preflight(monkeypatch, kind):
    _configure(monkeypatch, {})
    monkeypatch.setattr(safe_fetch, "resolve_runtime_allowed_ips", _forbidden)
    with safe_fetch.build_safe_http_client(timeout=httpx.Timeout(2), connector=kind) as client:
        with pytest.raises(safe_fetch.UnsafeTargetError, match="destination policy"):
            client.post("https://disallowed.example/path")


@pytest.mark.parametrize("ip", [
    "169.254.5.13", "fe80::10", "::ffff:169.254.5.13", "224.0.0.1",
    "0.0.0.0", "0.1.2.3", "::", "ff01::1", "255.255.255.255",
])
def test_private_opt_in_does_not_authorize_link_local_or_non_unicast(monkeypatch, ip):
    _configure(monkeypatch, {"ai": ["https://model.example"]})
    monkeypatch.setattr(safe_fetch, "resolve_runtime_allowed_ips", lambda *a, **kw: [ip])
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", _forbidden)
    with safe_fetch.build_safe_http_client(timeout=httpx.Timeout(1), connector="ai", allow_private_network=True) as client:
        with pytest.raises(safe_fetch.UnsafeTargetError, match="not allowed"):
            client.post("https://model.example/v1")


def test_private_access_is_still_separately_required(monkeypatch):
    _configure(monkeypatch, {"webhook": ["https://127.0.0.1:8080"]})
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", _forbidden)
    with safe_fetch.build_safe_http_client(timeout=httpx.Timeout(1), connector="webhook") as client:
        with pytest.raises(safe_fetch.UnsafeTargetError, match="not allowed"):
            client.post("https://127.0.0.1:8080/hook")


def test_smtp_disallowed_transport_fails_before_network_or_notification(monkeypatch):
    _configure(monkeypatch, {"smtp": ["starttls://smtp.example.com:587"]})
    active = build_active_smtp_settings(_configured_smtp_instance())
    assert active.security == "none"
    assert smtp_transport.smtp_destination_allowed(replace(active, security="starttls"))
    assert not smtp_transport.smtp_destination_allowed(replace(active, security="starttls", host="other.example"))
    monkeypatch.setattr(socket, "getaddrinfo", _forbidden)
    with pytest.raises(OSError, match="destination policy"):
        smtp_transport.open_smtp_connection(active)
    for result in [
        smtp_integration.test_smtp_integration(active, recipient_email=None),
        smtp_integration.send_smtp_notification(active, event_type="rss_item_new"),
    ]:
        assert not result.success and result.error_code == "validation_error"
        assert "destination policy" in result.error


def test_smtp_resolution_pins_only_permitted_addresses(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.1.1", 587)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", 587)),
    ])
    records = smtp_transport._resolve_smtp_addresses("mail.example", 587, operation_deadline=time.perf_counter() + 2)
    assert [entry.socket_address for entry in records] == [("10.0.0.2", 587)]
