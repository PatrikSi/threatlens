"""Model egress masking, isolated evaluator failures and durable request identity."""
import copy
import json
import subprocess

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.models.ai_provider_attempt_receipt import AIProviderAttemptReceipt
from app.models.ai_task_event import AITaskEvent
from app.services import bounded_regex
from app.services.ai_provider_client import AIIntegrationError, call_ai_json
from app.services.ai_qualification_cases import qualification_messages
from app.services.ai_redaction import redact_messages
from app.services.ai_request_identity import ai_request_fingerprint
from app.services.ai_request_runtime import AIProviderAttemptReplayBlockedError
from app.services.research_runtime import _messages
from tests.unit.test_ai_provider_client import _active_settings
from tests.unit.test_ai_request_runtime import _run_request, _task_run

SECRET = "demo-INTERNAL-12345"
PATTERNS = ("(?i)demo-internal", "INTERNAL-[0-9]+", "Žilina", r"line1\s+line2")


def _settings(monkeypatch, patterns=PATTERNS):
    monkeypatch.setenv("AI_REDACTION_PATTERNS_JSON", json.dumps(patterns))
    get_settings.cache_clear()
    return get_settings()


def _client(requests, statuses):
    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        status = statuses[len(requests) - 1]
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "gateway busy"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    def factory(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(handle))

    return factory


@pytest.mark.parametrize("value", [
    " ", "not JSON", '[]', '{}', '[""]', '["  "]', '[23]', '["a*"]', '["["]',
    json.dumps(["one"] * 65), json.dumps(["z" * 4001]), '["private-value("]',
], ids=["spaces", "text", "empty", "object", "blank", "whitespace", "number", "zero", "invalid",
        "many", "long", "hidden-input"])
def test_bad_configuration_does_not_disable_redaction_or_reveal_patterns(value):
    with pytest.raises(ValidationError) as error:
        Settings(ai_redaction_patterns_json=value)
    assert "private-value" not in str(error.value)


def test_user_messages_mask_decoded_fields_and_preserve_json_and_sources(monkeypatch):
    settings = _settings(monkeypatch)
    assert "demo-internal" not in repr(settings)
    assert "ai_redaction_patterns_json" not in settings.model_dump()
    item = {
        "summary": 'Office in "Žilina" on line1\nline2',
        "title": SECRET,
        "score": -1.27e-7,
        "notes": [None, False, 2, {"nested": SECRET}],
    }
    messages = [
        {"role": "system", "content": "Protect " + SECRET},
        {"role": "user", "content": json.dumps({"item": item})},
    ]
    original = copy.deepcopy(messages)
    requests = []
    result = call_ai_json(_active_settings(), messages=messages, client_factory=_client(requests, [200]))
    posted = requests[0]
    assert posted["model"] == _active_settings().model
    assert posted["messages"][0]["content"] == "Protect ***"
    sent = json.loads(posted["messages"][1]["content"])["item"]
    assert sent == {
        "summary": 'Office in "***" on ***',
        "title": "***", "score": -1.27e-7, "notes": [None, False, 2, {"nested": "***"}],
    }
    assert messages == original
    assert result.request_payload == posted
    assert result.prompt_char_count == sum(len(msg["content"]) for msg in posted["messages"])
    assert "INTERNAL" not in repr(result)


def test_research_questions_external_evidence_and_tool_definitions_are_masked(monkeypatch):
    _settings(monkeypatch)
    messages = _messages(
        {"question": SECRET, "scope": {}, "sources": [{"summary": SECRET}],
         "evidence": [{"quote": SECRET}], "budget": {"max_steps": 1}},
        [{"description": SECRET}], 1, previous_tool_result={"result": SECRET},
    )
    requests = []
    call_ai_json(_active_settings(), messages=messages, client_factory=_client(requests, [200]))
    envelope = json.loads(requests[0]["messages"][-1]["content"])
    assert "INTERNAL" not in repr(envelope)
    assert envelope["question"] == envelope["previous_tool_result"]["result"] == "***"


@pytest.mark.parametrize("feature", ["report", "report_section", "extraction", "hunt"])
def test_probe_inputs_use_the_same_redaction_boundary(monkeypatch, feature):
    _settings(monkeypatch, ["BeaconExample"])
    requests = []
    messages = qualification_messages(feature)
    assert "BeaconExample" in repr(messages)
    call_ai_json(_active_settings(), messages=messages, client_factory=_client(requests, [200]))
    assert "BeaconExample" not in repr(requests)


@pytest.mark.parametrize("content, pattern", [
    ("A" * 20_000 + "!", "(A+)+$"),
    ("aaa", "(?=a)"),
    ("a" * 50_001, "a"),
    ("x" * 2_000_001, "x"),
    (json.dumps({SECRET: "key"}), "INTERNAL"),
    ('{"count": 212121}', "212121"),
    ('{"bad":"unterminated', "never"),
], ids=["timeout", "zero-width", "matches", "size", "key", "number", "malformed"])
def test_redaction_failures_are_safe_never_sent_outcomes(monkeypatch, content, pattern):
    _settings(monkeypatch, [pattern])
    with pytest.raises(AIIntegrationError) as result:
        call_ai_json(
            _active_settings(), messages=[{"role": "user", "content": content}],
            client_factory=lambda **kwargs: pytest.fail("No network client permitted"),
        )
    error = result.value
    assert error.retryable is False
    assert error.provider_io_outcome == "not_sent"
    assert error.failure_category == "redaction_failed"
    assert error.request_payload is None
    assert SECRET not in repr(error.debug_payload())


def test_disabled_and_invalid_evaluator_responses(monkeypatch):
    messages = [{"role": "user", "content": SECRET}]
    monkeypatch.setattr(bounded_regex, "_invoke_worker", lambda body: {})
    assert redact_messages(messages, ()) is messages
    with pytest.raises(ValueError, match="invalid response"):
        redact_messages(messages, PATTERNS)


def test_durable_request_binds_rules_and_original_source(monkeypatch):
    def fingerprint(content):
        return ai_request_fingerprint(
            active=_active_settings(), feature_type="research",
            messages=[{"role": "user", "content": content}],
            item_id=None, report_id=None, daily_brief_id=None, requested_max_tokens=500,
        )

    original = fingerprint(SECRET)
    _settings(monkeypatch)
    masked = fingerprint(SECRET)
    other_source = fingerprint(SECRET + "2")
    _settings(monkeypatch, ["demo-INTERNAL-[0-9]+"])
    assert len({original, masked, other_source, fingerprint(SECRET)}) == 4


def test_retries_submit_only_masked_content_and_preserve_receipts(monkeypatch, db_session):
    _settings(monkeypatch)
    active = _active_settings()
    active.request_max_retries = 1
    task = _task_run(db_session)
    requests = []
    result = _run_request(
        db_session, active=active, task_run_id=task.id,
        messages=[{"role": "user", "content": SECRET}],
        call_provider=lambda profile, **kwargs: call_ai_json(profile, client_factory=_client(requests, [503, 200]), **kwargs),
    )
    assert result.attempt_count == len(requests) == 2
    assert "INTERNAL" not in repr(requests)
    receipts = list(db_session.scalars(select(AIProviderAttemptReceipt).where(
        AIProviderAttemptReceipt.task_run_id_snapshot == task.id,
    ).order_by(AIProviderAttemptReceipt.attempt_number)))
    assert [row.state for row in receipts] == ["failed", "succeeded"]
    assert receipts[0].request_fingerprint == receipts[1].request_fingerprint
    events = db_session.scalars(select(AITaskEvent).where(AITaskEvent.task_run_id == task.id))
    assert "INTERNAL" not in repr([event.payload_json for event in events])


def test_worker_failure_settles_without_retry_or_unsafe_replay(monkeypatch, db_session):
    _settings(monkeypatch)
    task = _task_run(db_session)
    active = _active_settings()
    active.request_max_retries = 2
    requests = []
    kwargs = dict(
        active=active, task_run_id=task.id, messages=[{"role": "user", "content": SECRET}],
        call_provider=lambda profile, **kw: call_ai_json(profile, client_factory=_client(requests, [200]), **kw),
    )

    def unavailable(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("synthetic-worker", 1)

    monkeypatch.setattr(bounded_regex, "_invoke_worker", unavailable)
    with pytest.raises(AIIntegrationError, match="redaction failed"):
        _run_request(db_session, **kwargs)
    receipts = list(db_session.scalars(select(AIProviderAttemptReceipt).where(
        AIProviderAttemptReceipt.task_run_id_snapshot == task.id,
    )))
    assert len(receipts) == 1
    assert receipts[0].state == "failed"
    assert receipts[0].retryable is False
    assert receipts[0].io_outcome == "not_sent"
    monkeypatch.setenv("AI_REDACTION_PATTERNS_JSON", "")
    get_settings.cache_clear()
    with pytest.raises(AIProviderAttemptReplayBlockedError):
        _run_request(db_session, **kwargs)
    assert requests == []


def test_runtime_policy_change_does_not_send_unmasked_retry(monkeypatch, db_session):
    settings = _settings(monkeypatch)
    active = _active_settings()
    active.request_max_retries = 1
    requests = []
    with pytest.raises(AIIntegrationError, match="redaction policy changed"):
        _run_request(
            db_session, active=active, task_run_id=_task_run(db_session).id,
            messages=[{"role": "user", "content": SECRET}],
            call_provider=lambda profile, **kw: call_ai_json(profile, client_factory=_client(requests, [503, 200]), **kw),
            retry_delay_seconds=1,
            sleep=lambda _: monkeypatch.setattr(settings, "ai_redaction_patterns_json", ()),
        )
    assert len(requests) == 1
    assert "INTERNAL" not in repr(requests)


def test_summary_and_brief_prompts_mask_system_source_and_company_fields(monkeypatch, db_session):
    from dataclasses import replace
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from app.services.ai_config import load_active_ai_settings
    from app.services.ai_integration import _call_ai_json
    from app.services.ai_prompting import build_daily_brief_messages, build_item_enrichment_messages

    _settings(monkeypatch)
    active = replace(
        load_active_ai_settings(db_session), ai_enabled=True, ai_configured=True,
        global_instructions=SECRET, company_profile_text=SECRET, company_keywords=[SECRET],
        item_enrichment_system_prompt="[Internal] " + SECRET,
        base_url="https://synthetic-provider.example/v1", api_key=None, model="fixture",
    )
    now = datetime.now(timezone.utc)
    row = SimpleNamespace(
        title=SECRET, summary=SECRET, url=None, canonical_url=None, published_at=now,
        id="item", feed_name=SECRET, primary_category="example", ai_summary=SECRET,
        relevance_score=None, relevance_label=None,
    )
    summary = build_item_enrichment_messages(
        active, item=row, article=SimpleNamespace(text=SECRET),
        classification=None, feed=SimpleNamespace(name=SECRET), tag_names=[SECRET],
    )
    brief = build_daily_brief_messages(active, item_rows=[row], window_start=now, window_end=now)
    requests = []
    monkeypatch.setattr("app.services.ai_integration.build_safe_http_client", _client(requests, [200, 200]))
    for messages in [summary, brief]:
        _call_ai_json(active, messages=messages)
        assert SECRET in repr(messages)
    assert len(requests) == 2
    assert "INTERNAL" not in repr(requests)
