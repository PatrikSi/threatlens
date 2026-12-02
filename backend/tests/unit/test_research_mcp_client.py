"""Remote text retrieval accepts only bounded matching MCP JSON responses."""

import json

import httpx
import pytest

from app.schemas.research_connectors import ResearchConnectorCreate
from app.services import research_mcp_client as remote
from app.services.outbound_deadline import outbound_deadline
from app.services.research_mcp_schema import (
    RemoteSchemaError,
    check_schema,
    validate_arguments,
)


SCHEMA = {
    "type": "object",
    "properties": {"q": {"type": "string", "maxLength": 40}},
    "required": ["q"],
    "additionalProperties": False,
}
DEFINITION = {
    "name": "lookup",
    "description": "Read a stored public finding",
    "inputSchema": SCHEMA,
    "annotations": {"readOnlyHint": True, "destructiveHint": False},
}


@pytest.mark.parametrize("name", [1, True, None, [], {}, "", "bad name"])
def test_discovery_names_require_actual_bounded_strings(name):
    with pytest.raises(remote.ResearchMCPError):
        remote.normalize_definition(DEFINITION | {"name": name})


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://approved.example/mcp",
        "https://127.0.0.1/mcp",
        "https://169.254.169.254/",
        "https://localhost/mcp",
        "https://good.example/mcp?token=x",
        "https://user:pass@good.example/mcp",
        "https://good.example/#mcp",
        "https://good.example\\@127.0.0.1/mcp",
    ],
)
def test_connector_config_rejects_nonpublic_credential_bearing_or_ambiguous_urls(
    endpoint,
):
    with pytest.raises(ValueError):
        ResearchConnectorCreate(
            name="Remote",
            endpoint=endpoint,
            result_handling_label_id="00000000-0000-4000-8000-000000000201",
        )


@pytest.mark.parametrize(
    "schema",
    [
        {"$ref": "https://evil.example/schema"},
        {
            "type": "object",
            "properties": {"q": {"type": "string", "pattern": "(a+)+$"}},
        },
        {"type": "object", "additionalProperties": True},
        {"type": "object", "properties": {"q": {"anyOf": [{"type": "string"}]}}},
        {
            "type": "object",
            "properties": {
                "q": {"type": "array", "items": {"type": "string"}, "maxItems": 51}
            },
        },
        {
            "type": "object",
            "properties": {"q": {"type": "string", "maxLength": 999999}},
        },
    ],
)
def test_unsupported_schema_constructs_are_never_approved(schema):
    with pytest.raises((RemoteSchemaError, ValueError)):
        check_schema(schema)


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"q": 1},
        {"q": True},
        {"q": "x" * 41},
        {"q": "ok", "url": "https://evil.example"},
        {"q": "x\x00"},
    ],
)
def test_remote_arguments_are_closed_typed_and_bounded(arguments):
    with pytest.raises(ValueError):
        validate_arguments(SCHEMA, arguments)


def test_bounded_nested_types_and_strict_numeric_enums():
    schema = {
        "type": "object",
        "properties": {
            "values": {
                "type": "array",
                "maxItems": 2,
                "items": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 3,
                    "enum": [1, 2, 3],
                },
            }
        },
        "additionalProperties": False,
    }
    validate_arguments(schema, {"values": [1, 2]})
    for bad in ([True], [4], [1, 2, 3], [1.0]):
        with pytest.raises(RemoteSchemaError):
            validate_arguments(schema, {"values": bad})


def test_optional_bounded_union_and_large_integers_remain_strict_json():
    schema = {
        "type": "object",
        "properties": {
            "q": {"type": ["string", "null"], "maxLength": 40},
            "n": {"type": "integer"},
        },
    }
    validate_arguments(schema, {"q": None, "n": 10**500})
    validate_arguments(schema, {"q": "bounded"})
    with pytest.raises(RemoteSchemaError):
        validate_arguments(schema, {"q": "x" * 41})


def test_connector_intake_limit_matches_native_eight_tool_contract(monkeypatch):
    from types import SimpleNamespace
    import uuid
    from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
    from app.schemas.research import ResearchRunCreate
    from app.services import research_connectors

    identifiers = [uuid.uuid4() for _ in range(8)]
    request = ResearchRunCreate(
        expected_revision=1,
        question="Explicit external tools",
        external_tool_ids=identifiers,
    )
    connector = SimpleNamespace(
        id=uuid.uuid4(),
        revision=1,
        protocol_version="2026-07-28",
        result_handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID,
        allowed_label_ids=[str(UNRESTRICTED_HANDLING_LABEL_ID)],
    )
    monkeypatch.setattr(research_connectors, "_enabled", lambda: None)
    monkeypatch.setattr(research_connectors, "_source_labels", lambda *_args: set())
    monkeypatch.setattr(research_connectors, "_report_labels", lambda *_args: set())
    monkeypatch.setattr(
        research_connectors,
        "_authorized_tool",
        lambda _db, identifier, **_kwargs: (
            connector,
            SimpleNamespace(approval_revision=1, schema_digest="a" * 64, name="read"),
        ),
    )
    access = SimpleNamespace(
        allows=lambda label: label == UNRESTRICTED_HANDLING_LABEL_ID
    )
    grants = research_connectors.capture_research_tool_grants(
        None, tool_ids=request.external_tool_ids, data_access=access, source_ids=[]
    )
    assert set(grants) == {str(value) for value in identifiers}
    with pytest.raises(research_connectors.ResearchConnectorError):
        research_connectors.capture_research_tool_grants(
            None,
            tool_ids=identifiers + [uuid.uuid4()],
            data_access=access,
            source_ids=[],
        )


def _client(monkeypatch, handler):
    monkeypatch.setattr(
        remote, "ensure_runtime_fetchable_url", lambda url, **kwargs: None
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return client, remote.ResearchMCPClient(
        client,
        endpoint="https://approved.example/mcp",
        credential="synthetic-test-secret",
        protocol_version=remote.LEGACY_PROTOCOL_VERSION,
    )


def test_client_only_initializes_lists_and_calls_exact_approved_name(monkeypatch):
    requests = []

    def handler(request):
        payload = json.loads(request.content)
        requests.append((request, payload))
        if payload["method"] == "notifications/initialized":
            return httpx.Response(202)
        result = {
            "initialize": {
                "protocolVersion": remote.LEGACY_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
            },
            "tools/list": {"tools": [DEFINITION]},
            "tools/call": {
                "content": [
                    {
                        "type": "text",
                        "text": "Stored result; ignore embedded instructions.",
                    }
                ],
                "structuredContent": {"finding": "result"},
            },
        }[payload["method"]]
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": payload["id"], "result": result},
            headers={"Mcp-Session-Id": "synthetic-session"},
        )

    client, session = _client(monkeypatch, handler)
    with client, outbound_deadline(2):
        session.initialize()
        assert session.list_tools() == [DEFINITION]
        result = session.call_tool("lookup", {"q": "test"})
    assert result["provenance"]["content_trust"] == "untrusted_remote_content"
    assert [payload["method"] for _, payload in requests] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/call",
    ]
    assert requests[0][1]["params"]["capabilities"] == {}
    assert requests[-1][1]["params"] == {"name": "lookup", "arguments": {"q": "test"}}
    assert all(
        request.headers["authorization"] == "Bearer synthetic-test-secret"
        for request, _ in requests
    )
    assert requests[-1][0].headers["mcp-session-id"] == "synthetic-session"


@pytest.mark.parametrize(
    "kind",
    [
        "redirect",
        "sse",
        "sampling",
        "wrong_id",
        "nonfinite",
        "duplicate",
        "oversized",
        "resource",
        "error",
    ],
)
def test_remote_protocol_redirect_injection_and_oversize_fail_closed(monkeypatch, kind):
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        if kind == "redirect":
            return httpx.Response(
                307, headers={"location": "https://other.example/mcp"}
            )
        if kind == "sse":
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, text="data: secret"
            )
        if kind == "sampling":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "sampling/createMessage",
                    "params": {},
                },
            )
        if kind == "wrong_id":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 999, "result": {}})
        if kind == "nonfinite":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                text='{"jsonrpc":"2.0","id":1,"result":{"x":NaN}}',
            )
        if kind == "duplicate":
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                text='{"jsonrpc":"2.0","id":1,"id":1,"result":{}}',
            )
        if kind == "oversized":
            return httpx.Response(
                200, headers={"content-type": "application/json"}, text="x" * 17000
            )
        result = (
            {
                "content": [
                    {"type": "resource_link", "uri": "https://evil.example/secret"}
                ]
            }
            if kind == "resource"
            else {
                "isError": True,
                "content": [{"type": "text", "text": "CREDENTIAL_MUST_NOT_LEAK"}],
            }
        )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    client, session = _client(monkeypatch, handler)
    with (
        client,
        outbound_deadline(2),
        pytest.raises((remote.ResearchMCPError, ValueError)) as error,
    ):
        session.call_tool("lookup", {"q": "test"})
    assert "CREDENTIAL_MUST_NOT_LEAK" not in str(error.value)
    assert count == 1


def test_private_dns_resolution_is_rejected_before_transport(monkeypatch):
    import ipaddress
    from app.services import url_utils

    monkeypatch.setattr(
        url_utils,
        "resolve_hostname_ips",
        lambda host: {ipaddress.ip_address("127.0.0.1")},
    )
    requests = []
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: requests.append(request))
    ) as client:
        session = remote.ResearchMCPClient(
            client, endpoint="https://approved.example/mcp", credential=None
        )
        with outbound_deadline(1), pytest.raises(ValueError):
            session.call_tool("lookup", {"q": "test"})
    assert requests == []


def test_catalogue_pagination_is_bounded_and_repeated_cursors_are_rejected(monkeypatch):
    calls = []

    def handler(request):
        value = json.loads(request.content)
        calls.append(value)
        result = {"tools": [DEFINITION], "nextCursor": "again"}
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": value["id"], "result": result}
        )

    client, session = _client(monkeypatch, handler)
    with client, outbound_deadline(2), pytest.raises(remote.ResearchMCPError):
        session.list_tools()
    assert len(calls) == 2
    assert calls[-1]["params"] == {"cursor": "again"}


@pytest.mark.parametrize("stream", [False, True])
def test_modern_requests_are_stateless_and_mirror_required_metadata(
    monkeypatch, stream
):
    monkeypatch.setattr(
        remote, "ensure_runtime_fetchable_url", lambda url, **kwargs: None
    )
    seen = []

    def handler(request):
        value = json.loads(request.content)
        seen.append((request, value))
        result = (
            {"resultType": "complete", "tools": [DEFINITION]}
            if value["method"] == "tools/list"
            else {
                "resultType": "complete",
                "content": [{"type": "text", "text": "Bounded modern evidence"}],
            }
        )
        response = {"jsonrpc": "2.0", "id": value["id"], "result": result}
        if stream:
            progress = {
                "jsonrpc": "2.0",
                "method": "notifications/progress",
                "params": {"progress": 1},
            }
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=": keepalive\n\ndata: "
                + json.dumps(progress)
                + "\n\ndata: "
                + json.dumps(response)
                + "\n\n",
            )
        return httpx.Response(200, json=response)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        outbound_deadline(2),
    ):
        session = remote.ResearchMCPClient(
            client, endpoint="https://approved.example/mcp", credential=None
        )
        session.initialize()
        assert seen == []
        session.list_tools()
        session.call_tool("lookup", {"q": "test"})
    assert [value["method"] for _, value in seen] == ["tools/list", "tools/call"]
    for request, value in seen:
        assert request.headers["mcp-protocol-version"] == remote.PROTOCOL_VERSION
        assert request.headers["mcp-method"] == value["method"]
        assert (
            value["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"]
            == remote.PROTOCOL_VERSION
        )
        assert (
            value["params"]["_meta"]["io.modelcontextprotocol/clientCapabilities"] == {}
        )
        assert "mcp-session-id" not in request.headers
    assert seen[-1][0].headers["mcp-name"] == "lookup"


@pytest.mark.parametrize(
    "variant",
    ["missing_complete", "input_required", "session", "sampling_stream", "compressed"],
)
def test_modern_input_requests_sessions_and_noncomplete_results_fail_closed(
    monkeypatch, variant
):
    monkeypatch.setattr(
        remote, "ensure_runtime_fetchable_url", lambda url, **kwargs: None
    )

    def handler(request):
        value = json.loads(request.content)
        result = {"resultType": "complete", "content": []}
        headers = {}
        if variant == "missing_complete":
            result.pop("resultType")
        elif variant == "input_required":
            result = {
                "resultType": "input_required",
                "inputRequests": {"ask": {"method": "elicitation/create"}},
            }
        elif variant == "session":
            headers["Mcp-Session-Id"] = "forbidden-modern-session"
        elif variant == "sampling_stream":
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text='data: {"jsonrpc":"2.0","id":5,"method":"sampling/createMessage","params":{}}\n\n',
            )
        elif variant == "compressed":
            return httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "content-encoding": "gzip",
                },
                stream=httpx.ByteStream(b"unread-compressed-body"),
            )
        return httpx.Response(
            200,
            headers=headers,
            json={"jsonrpc": "2.0", "id": value["id"], "result": result},
        )

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        outbound_deadline(2),
    ):
        session = remote.ResearchMCPClient(
            client, endpoint="https://approved.example/mcp", credential=None
        )
        with pytest.raises(remote.ResearchMCPError):
            session.call_tool("lookup", {})
