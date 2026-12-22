from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import urlsplit

import httpx

from app.core.ai_endpoints import chat_completion_url
from app.core.ai_limits import MAX_AI_COMPLETION_TOKENS
from app.core.config import get_settings
from app.core.connector_origins import http_connector_allowed
from app.core.logging_config import redact_log_text
from app.services.ai_config import ActiveAISettings, is_shared_ai_base_url_allowed
from app.services.ai_normalization import coerce_optional_int, normalize_optional_text
from app.services.ai_output_storage import diagnostic_storage_text, optional_storage_text
from app.services.ai_provider_protocol import build_provider_request_payload
from app.services.ai_redaction import redact_messages
from app.services.ai_provider_exchange import sanitize_provider_exchange
from app.services.safe_fetch import SafeFetchError
from app.services.bounded_response import ResponseBodyTooLarge, read_bounded_response
from app.services.outbound_deadline import OutboundDNSDeadlineExceeded, outbound_deadline
from app.services.ai_failure_categories import http_failure_category, transport_failure_category


AIProviderIOOutcome = Literal["not_sent", "response_received", "ambiguous"]
AI_PROVIDER_IO_NOT_SENT: AIProviderIOOutcome = "not_sent"
AI_PROVIDER_IO_RESPONSE_RECEIVED: AIProviderIOOutcome = "response_received"
AI_PROVIDER_IO_AMBIGUOUS: AIProviderIOOutcome = "ambiguous"


class AIIntegrationError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        request_url: str | None = None,
        request_payload: dict[str, object] | None = None,
        response_body: str | None = None,
        response_json: object | None = None,
        status_code: int | None = None,
        retry_hint: str | None = None,
        retryable: bool = False,
        provider_io_outcome: AIProviderIOOutcome = AI_PROVIDER_IO_AMBIGUOUS,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
        latency_ms: int | None = None,
        failure_category: str | None = None,
    ):
        super().__init__(diagnostic_storage_text(message, limit=20_000))
        self.request_url = request_url
        self.request_payload = request_payload
        self.response_body = response_body
        self.response_json = response_json
        self.status_code = status_code
        self.retry_hint = retry_hint
        self.retryable = retryable
        self.provider_io_outcome = provider_io_outcome
        self.failure_category = failure_category
        # Failed generations (including reasoning-only truncation) can still
        # consume billable tokens. Invalid optional telemetry must not turn a
        # received response into an ambiguous transport failure.
        usage = response_json.get("usage") if isinstance(response_json, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        self.prompt_tokens = coerce_optional_int(
            prompt_tokens if prompt_tokens is not None else usage.get("prompt_tokens")
        )
        self.completion_tokens = coerce_optional_int(
            completion_tokens if completion_tokens is not None else usage.get("completion_tokens")
        )
        self.total_tokens = coerce_optional_int(
            total_tokens if total_tokens is not None else usage.get("total_tokens")
        )
        self.latency_ms = coerce_optional_int(latency_ms)
        self.attempt_count = 1

    def debug_payload(self) -> dict[str, object]:
        payload = sanitize_provider_exchange(
            request_url=self.request_url,
            request_payload=self.request_payload,
            response_body=self.response_body,
            response_json=self.response_json,
            status_code=self.status_code,
            finish_reason=None,
        )
        if self.retry_hint:
            payload["retry_hint"] = self.retry_hint
        payload["retryable"] = self.retryable
        payload["provider_io_outcome"] = self.provider_io_outcome
        return payload


@dataclass(frozen=True)
class AICompletionResult:
    payload: dict[str, object]
    provider: str
    model: str | None
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    prompt_char_count: int = 0
    response_char_count: int = 0
    request_url: str | None = None
    request_payload: dict[str, object] | None = None
    response_body: str | None = None
    response_json: object | None = None
    status_code: int | None = None
    finish_reason: str | None = None
    attempt_count: int = 1


def call_ai_json(
    active: ActiveAISettings,
    *,
    messages: list[dict[str, str]],
    client_factory: Callable[..., Any],
    max_completion_tokens: int | None = None,
) -> AICompletionResult:
    if not active.ai_enabled:
        raise AIIntegrationError(
            "AI features are disabled",
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        )
    if configuration_error := getattr(active, "configuration_error", None):
        raise AIIntegrationError(
            configuration_error,
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        )
    if not active.ai_configured or not active.base_url or not active.model:
        raise AIIntegrationError(
            "AI settings are incomplete",
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        )
    try:
        request_url = build_chat_completion_url(active.base_url)
    except ValueError as exc:
        raise AIIntegrationError(
            str(exc), retryable=False, provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        ) from exc
    if getattr(active, "provider_id", None) is not None:
        from app.services.ai_provider_selection import provider_origin

        if provider_origin(active.base_url) != active.credential_origin:
            raise AIIntegrationError(
                "AI provider credentials do not match the selected destination. Reload AI settings.",
                retryable=False,
                provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
            )
    elif not is_shared_ai_base_url_allowed(active.base_url, api_key=active.api_key):
        raise AIIntegrationError(
            "AI base URL does not match the server AI_API_KEY_BASE_URL credential destination. Reload AI settings.",
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        )
    requested_tokens = max_completion_tokens if max_completion_tokens is not None else active.max_completion_tokens
    if type(requested_tokens) is not int or not 128 <= requested_tokens <= MAX_AI_COMPLETION_TOKENS:
        raise AIIntegrationError(
            f"AI completion tokens must be a whole number between 128 and {MAX_AI_COMPLETION_TOKENS:,}. Review AI settings.",
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        )
    runtime_settings = get_settings()
    if not http_connector_allowed(runtime_settings.outbound_connector_origins_json, "ai", request_url):
        raise AIIntegrationError(
            "AI endpoint blocked by the server connector destination policy.",
            failure_category="destination_denied", provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
            retryable=False,
        )
    try:
        messages = redact_messages(messages, runtime_settings.ai_redaction_patterns_json)
    except (ValueError, TypeError, RecursionError):
        # This is known not sent. Do not retain the prompt or expose evaluator
        # details through the request error, task history or retry diagnostics.
        raise AIIntegrationError(
            "AI input redaction failed. Review the server redaction rules and input budgets.",
            failure_category="redaction_failed", provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
            retryable=False,
        ) from None
    request_payload = build_provider_request_payload(active, messages, requested_tokens)
    headers = {"Content-Type": "application/json"}
    if active.api_key:
        headers["Authorization"] = f"Bearer {active.api_key}"

    started_at = time.perf_counter()
    timeout = httpx.Timeout(
        connect=active.request_timeout_seconds,
        read=active.request_timeout_seconds,
        write=active.request_timeout_seconds,
        pool=active.request_timeout_seconds,
    )
    transport_options = {}
    if urlsplit(active.base_url).scheme == "http":
        transport_options["private_network_only"] = True
    try:
        with outbound_deadline(active.request_timeout_seconds), client_factory(
            timeout=timeout,
            headers={"User-Agent": runtime_settings.fetch_user_agent},
            allow_private_network=runtime_settings.allow_private_network_ai,
            connector="ai",
            **transport_options,
        ) as client:
            with client.stream("POST", request_url, headers=headers, json=request_payload) as streamed:
                body = read_bounded_response(streamed, runtime_settings.ai_response_max_bytes)
                # The capped body is already decoded. Preserve JSON charset handling
                # without applying Content-Encoding a second time.
                response_headers = dict(streamed.headers)
                response_headers.pop("content-encoding", None)
                response = httpx.Response(
                    streamed.status_code, headers=response_headers, content=body,
                    request=streamed.request,
                )
                response.raise_for_status()
    except ResponseBodyTooLarge as exc:
        raise AIIntegrationError(
            "AI response exceeds configured byte cap",
            failure_category="response_too_large",
            request_url=request_url,
            request_payload=request_payload,
            status_code=streamed.status_code,
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        ) from exc
    except httpx.HTTPStatusError as exc:
        response_body = _redact_response_text(exc.response.text, active.api_key)
        try:
            response_json: object | None = _redact_response_value(exc.response.json(), active.api_key)
        except (ValueError, RecursionError):
            response_json = None
        provider_error_message = _safe_provider_error(response_json, active.api_key)
        raise AIIntegrationError(
            provider_error_message or f"AI request failed: {exc}",
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            response_json=response_json,
            status_code=exc.response.status_code,
            retryable=ai_status_code_is_retryable(exc.response.status_code),
            failure_category=http_failure_category(exc.response.status_code),
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
            latency_ms=int((time.perf_counter() - started_at) * 1000),
        ) from exc
    except (
        OutboundDNSDeadlineExceeded,
        httpx.ConnectError,
        httpx.ConnectTimeout,
        httpx.PoolTimeout,
        httpx.InvalidURL,
        httpx.UnsupportedProtocol,
        SafeFetchError,
    ) as exc:
        raise AIIntegrationError(
            f"AI request failed: {exc}",
            failure_category=transport_failure_category(exc),
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            request_url=request_url,
            request_payload=request_payload,
            retryable=True,
            provider_io_outcome=AI_PROVIDER_IO_NOT_SENT,
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise AIIntegrationError(
            f"AI request outcome is unknown: {exc}",
            failure_category=transport_failure_category(exc),
            latency_ms=int((time.perf_counter() - started_at) * 1000),
            request_url=request_url,
            request_payload=request_payload,
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_AMBIGUOUS,
        ) from exc

    latency_ms = int((time.perf_counter() - started_at) * 1000)
    response_body = _redact_response_text(response.text, active.api_key)
    try:
        payload = _redact_response_value(response.json(), active.api_key)
    except (ValueError, RecursionError) as exc:
        raise AIIntegrationError(
            "AI endpoint returned non-JSON output",
            failure_category="invalid_json",
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            status_code=response.status_code,
            latency_ms=latency_ms,
            retryable=True,
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        ) from exc
    provider_error_message = _safe_provider_error(payload, active.api_key)
    if provider_error_message:
        raise AIIntegrationError(
            provider_error_message,
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            response_json=payload,
            status_code=response.status_code,
            latency_ms=latency_ms,
            retryable=not looks_like_provider_auth_error(provider_error_message),
            failure_category="provider_response_error",
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        )

    try:
        payload, choice, message = _first_message(payload)
    except (KeyError, IndexError, TypeError) as exc:
        raise AIIntegrationError(
            "AI endpoint returned an unexpected response shape",
            failure_category="invalid_output",
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            response_json=payload,
            status_code=response.status_code,
            latency_ms=latency_ms,
            retryable=True,
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        ) from exc

    finish_reason = choice.get("finish_reason")
    refusal = message.get("refusal")
    if finish_reason == "content_filter" or (
        isinstance(refusal, str) and bool(refusal.strip())
    ):
        raise AIIntegrationError(
            "AI provider declined the response under its content policy. "
            "Review the input and provider settings before retrying.",
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            response_json=payload,
            status_code=response.status_code,
            latency_ms=latency_ms,
            failure_category="provider_refusal",
            retry_hint="provider_content_filter" if finish_reason == "content_filter" else "provider_refusal",
            retryable=False,
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        )
    if finish_reason == "length":
        raise AIIntegrationError(
            "AI response was truncated by max_tokens before returning valid JSON. "
            f"The request allowed {requested_tokens:,} completion tokens. "
            "For reports, increase Initial report completion tokens and ensure the Model Context Window "
            "has room for both input and output. For other features, increase Default completion tokens. "
            "Stay within the selected model's limits; reasoning can also consume its token budget.",
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            response_json=payload,
            status_code=response.status_code,
            latency_ms=latency_ms,
            failure_category="truncated_output",
            retry_hint="expand_completion_budget",
            retryable=True,
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        )
    try:
        content = extract_message_content(message.get("content"))
        parsed = parse_ai_json_content(content)
    except AIIntegrationError as exc:
        raise AIIntegrationError(
            str(exc),
            failure_category="invalid_json",
            request_url=request_url,
            request_payload=request_payload,
            response_body=response_body,
            response_json=payload,
            status_code=response.status_code,
            latency_ms=latency_ms,
            retryable=True,
            provider_io_outcome=AI_PROVIDER_IO_RESPONSE_RECEIVED,
        ) from exc
    parsed = cast(dict[str, object], _redact_response_value(parsed, active.api_key))
    usage_value = payload.get("usage")
    usage = usage_value if isinstance(usage_value, dict) else {}
    reported_model = payload.get("model")
    prompt_char_count = sum(len(entry.get("content") or "") for entry in messages)
    return AICompletionResult(
        payload=parsed,
        provider=active.provider_type,
        model=optional_storage_text(reported_model, limit=255) or active.model,
        latency_ms=latency_ms,
        prompt_tokens=coerce_optional_int(usage.get("prompt_tokens")),
        completion_tokens=coerce_optional_int(usage.get("completion_tokens")),
        total_tokens=coerce_optional_int(usage.get("total_tokens")),
        prompt_char_count=prompt_char_count,
        response_char_count=len(content),
        request_url=request_url,
        request_payload=request_payload,
        response_body=response_body,
        response_json=payload,
        status_code=response.status_code,
        finish_reason=optional_storage_text(finish_reason, limit=255),
    )


def _first_message(
    payload: object,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("choices"), list):
        raise TypeError("The provider choices must be an array")
    choice = payload["choices"][0]
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise TypeError("The provider message must be an object")
    return payload, choice, choice["message"]


def build_chat_completion_url(base_url: str) -> str:
    return chat_completion_url(base_url)


def ai_status_code_is_retryable(status_code: int) -> bool:
    return status_code in {408, 409, 425, 429} or 500 <= status_code <= 599


def _redact_response_text(value: str, api_key: str | None) -> str:
    if not api_key:
        return value
    return value.replace(json.dumps(api_key)[1:-1], "[redacted]").replace(api_key, "[redacted]")


def _redact_response_value(value: object, api_key: str | None, depth: int = 0) -> object:
    """Provider replies can echo headers in any field, including diagnostic keys."""
    if not api_key:
        return value
    if depth > 32:
        return "[nested provider field omitted]"
    if isinstance(value, str):
        return value.replace(api_key, "[redacted]")
    if isinstance(value, dict):
        return {
            str(key).replace(api_key, "[redacted]"): _redact_response_value(entry, api_key, depth + 1)
            for key, entry in value.items()
        }
    if isinstance(value, list):
        return [_redact_response_value(entry, api_key, depth + 1) for entry in value]
    return value


def _safe_provider_error(payload: object | None, api_key: str | None) -> str | None:
    message = extract_provider_error_message(payload)
    if not message:
        return None
    if api_key:
        message = message.replace(api_key, "[redacted]")
    return redact_log_text(message, max_chars=1000)


def extract_provider_error_message(payload: object | None) -> str | None:
    if not isinstance(payload, dict):
        return None
    raw_error = payload.get("error")
    if isinstance(raw_error, str):
        return normalize_optional_text(raw_error)
    if isinstance(raw_error, dict):
        for key in ("message", "detail", "error"):
            value = normalize_optional_text(raw_error.get(key))
            if value:
                return value
    for key in ("message", "detail"):
        value = normalize_optional_text(payload.get(key))
        if value and "choices" not in payload:
            return value
    return None


def looks_like_provider_auth_error(message: str | None) -> bool:
    lowered = (message or "").lower()
    return any(
        fragment in lowered
        for fragment in (
            "401",
            "403",
            "unauthorized",
            "forbidden",
            "authentication required",
            "api key",
            "invalid key",
            "invalid token",
            "credentials",
        )
    )


def extract_message_content(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for entry in content:
            if isinstance(entry, dict):
                text_value = entry.get("text") or entry.get("content")
                if isinstance(text_value, str):
                    parts.append(text_value)
        return "\n".join(part for part in parts if part)
    raise AIIntegrationError("AI endpoint did not return text content")


def parse_ai_json_content(content: str) -> dict[str, object]:
    candidate = strip_code_fence_wrapper(content.strip())
    try:
        parsed = json.loads(candidate)
    except RecursionError as exc:
        raise AIIntegrationError("AI response JSON exceeds the supported nesting limit") from exc
    except ValueError as exc:
        recovered = extract_first_json_object(candidate)
        if recovered is None:
            recovered = repair_unclosed_json_object(candidate)
        if recovered is None:
            raise AIIntegrationError("AI response did not contain valid JSON") from exc
        parsed = recovered
    if not isinstance(parsed, dict):
        raise AIIntegrationError("AI response JSON must be an object")
    return parsed


def strip_code_fence_wrapper(candidate: str) -> str:
    if not candidate.startswith("```"):
        return candidate

    lines = candidate.splitlines()
    if not lines:
        return candidate
    if lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def extract_first_json_object(candidate: str) -> dict[str, object] | None:
    start = candidate.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(candidate)):
        char = candidate[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue
        if char == "{":
            depth += 1
            continue
        if char != "}":
            continue
        depth -= 1
        if depth != 0:
            continue
        try:
            parsed = json.loads(candidate[start : index + 1])
        except (ValueError, RecursionError):
            return None
        if not isinstance(parsed, dict):
            return None
        return parsed
    return None


def repair_unclosed_json_object(candidate: str) -> dict[str, object] | None:
    start = candidate.find("{")
    if start == -1:
        return None

    depth, in_string = scan_json_object_balance(candidate, start=start)
    if depth <= 0 or in_string:
        return None

    repaired = candidate + ("}" * depth)
    try:
        parsed = json.loads(repaired)
    except (ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed


def scan_json_object_balance(candidate: str, *, start: int) -> tuple[int, bool]:
    depth = 0
    in_string = False
    escape = False
    for char in candidate[start:]:
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue
        if char == "{":
            depth += 1
            continue
        if char == "}":
            depth -= 1
    return depth, in_string
