"""Pinned HTTPS MCP client with a deliberately closed read transport surface."""

from contextlib import contextmanager
import re

import httpx

from app.core.config import get_settings
from app.core.connector_origins import http_connector_allowed
from app.schemas.research_connectors import ResearchConnectorFields
from app.services.ai_output_storage import validate_output_storage
from app.services.mcp_protocol import parse_json
from app.services.outbound_deadline import check_outbound_deadline, outbound_deadline
from app.services.safe_fetch import build_safe_http_client
from app.services.url_utils import ensure_runtime_fetchable_url

PROTOCOL_VERSION = "2026-07-28"
LEGACY_PROTOCOL_VERSION = "2025-11-25"
MAX_DISCOVERY_BYTES = 65536
MAX_TOOL_BYTES = 16384


class ResearchMCPError(RuntimeError):
    code = "research_remote_unavailable"


def _read_response(response, *, max_bytes):
    content_type = (
        response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    )
    if content_type not in {"application/json", "text/event-stream"}:
        raise ResearchMCPError("The remote MCP response content type is unsupported.")
    body, pending, received, events = bytearray(), bytearray(), 0, 0
    for chunk in response.iter_bytes():
        received += len(chunk)
        check_outbound_deadline()
        if received > max_bytes:
            raise ResearchMCPError("The remote MCP response exceeded its byte limit.")
        if content_type == "application/json":
            body.extend(chunk)
            continue
        pending.extend(chunk)
        while True:
            positions = [
                (pending.find(separator), separator)
                for separator in (b"\n\n", b"\r\n\r\n")
            ]
            available = [
                (position, separator)
                for position, separator in positions
                if position >= 0
            ]
            if not available:
                break
            offset, separator = min(available, key=lambda entry: entry[0])
            event = bytes(pending[:offset])
            del pending[: offset + len(separator)]
            data = b"\n".join(
                line[5:].lstrip(b" ")
                for line in event.splitlines()
                if line.startswith(b"data:")
            )
            if not data:
                continue
            events += 1
            if events > 32:
                raise ResearchMCPError(
                    "The remote MCP stream exceeded its event limit."
                )
            value = parse_json(data)
            if not isinstance(value, dict):
                raise ResearchMCPError(
                    "The remote MCP stream contains an unsupported message."
                )
            if "method" in value:
                if "id" in value or value.get("method") not in {
                    "notifications/progress",
                    "notifications/message",
                }:
                    raise ResearchMCPError(
                        "Remote server requests and subscriptions are unsupported."
                    )
                continue
            return data
    if content_type == "text/event-stream":
        raise ResearchMCPError(
            "The remote MCP stream ended without a complete response."
        )
    return bytes(body)


def normalize_definition(value):
    if not isinstance(value, dict) or not re.fullmatch(
        r"[A-Za-z0-9_.-]{1,128}",
        value.get("name", "") if isinstance(value.get("name"), str) else "",
    ):
        raise ResearchMCPError("The remote tool definition is invalid.")
    description = value.get("description", "")
    schema = value.get("inputSchema")
    annotations = value.get("annotations", {})
    output = value.get("outputSchema")
    if (
        not isinstance(description, str)
        or len(description) > 2000
        or not isinstance(schema, dict)
        or not isinstance(annotations, dict)
        or (output is not None and not isinstance(output, dict))
    ):
        raise ResearchMCPError(
            "The remote tool definition exceeds the supported bounds."
        )
    result = {
        "name": value["name"],
        "description": description,
        "inputSchema": schema,
        "annotations": annotations,
    }
    if output is not None:
        result["outputSchema"] = output
    validate_output_storage(result, max_bytes=12288)
    return result


class ResearchMCPClient:
    def __init__(
        self, client, *, endpoint, credential, protocol_version=PROTOCOL_VERSION
    ):
        self.client = client
        self.endpoint = endpoint
        if protocol_version not in {PROTOCOL_VERSION, LEGACY_PROTOCOL_VERSION}:
            raise ResearchMCPError("The configured MCP protocol is unsupported.")
        self.protocol_version = protocol_version
        self.headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "MCP-Protocol-Version": protocol_version,
        }
        if credential is not None:
            self.headers["Authorization"] = "Bearer " + credential
        self.sequence = 0

    def rpc(self, method, params, *, max_bytes=MAX_DISCOVERY_BYTES, notification=False):
        check_outbound_deadline()
        if not http_connector_allowed(get_settings().outbound_connector_origins_json, "research_mcp", self.endpoint):
            raise ResearchMCPError("MCP endpoint blocked by the server connector destination policy.")
        ensure_runtime_fetchable_url(self.endpoint, allow_private_network=False)
        self.sequence += 1
        params = dict(params)
        headers = dict(self.headers)
        if self.protocol_version == PROTOCOL_VERSION:
            if notification:
                raise ResearchMCPError(
                    "Modern MCP research does not send notifications."
                )
            params["_meta"] = {
                "io.modelcontextprotocol/protocolVersion": self.protocol_version,
                "io.modelcontextprotocol/clientInfo": {
                    "name": "ThreatLens research",
                    "version": "1",
                },
                "io.modelcontextprotocol/clientCapabilities": {},
            }
            headers["Mcp-Method"] = method
            if method == "tools/call":
                headers["Mcp-Name"] = params["name"]
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            message["id"] = self.sequence
        # No redirect, retry, resource followup, independent server request or sampling.
        with self.client.stream(
            "POST",
            self.endpoint,
            headers=headers,
            json=message,
            follow_redirects=False,
        ) as response:
            check_outbound_deadline()
            if response.headers.get(
                "content-encoding", "identity"
            ).strip().lower() not in {"", "identity"}:
                raise ResearchMCPError("Compressed remote responses are unsupported.")
            if notification and response.status_code in {200, 202, 204}:
                # Even a notification response is drained within the byte/deadline cap.
                received = 0
                for chunk in response.iter_bytes():
                    received += len(chunk)
                    check_outbound_deadline()
                    if received > 2048:
                        raise ResearchMCPError(
                            "The remote notification response exceeded its limit."
                        )
                return None
            if response.status_code != 200:
                raise ResearchMCPError(
                    "The remote MCP response is unavailable or uses an unsupported transport."
                )
            session = response.headers.get("mcp-session-id")
            if session is not None:
                if self.protocol_version == PROTOCOL_VERSION:
                    raise ResearchMCPError(
                        "Modern MCP responses must not create transport sessions."
                    )
                if not re.fullmatch(r"[\x21-\x7e]{1,256}", session) or (
                    method != "initialize"
                    and session != self.headers.get("Mcp-Session-Id")
                ):
                    raise ResearchMCPError(
                        "The remote MCP session changed unexpectedly."
                    )
                self.headers["Mcp-Session-Id"] = session
            value = parse_json(_read_response(response, max_bytes=max_bytes))
            if (
                not isinstance(value, dict)
                or value.get("jsonrpc") != "2.0"
                or type(value.get("id")) is not int
                or value["id"] != self.sequence
                or set(value) != {"jsonrpc", "id", "result"}
                or not isinstance(value.get("result"), dict)
            ):
                raise ResearchMCPError(
                    "The remote MCP response is not a bounded matching result."
                )
            if (
                self.protocol_version == PROTOCOL_VERSION
                and value["result"].get("resultType") != "complete"
            ):
                raise ResearchMCPError(
                    "Remote input requests, sampling and incomplete results are unsupported."
                )
            return value["result"]

    def initialize(self):
        if self.protocol_version == PROTOCOL_VERSION:
            return
        result = self.rpc(
            "initialize",
            {
                "protocolVersion": self.protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "ThreatLens research", "version": "1"},
            },
        )
        if result.get("protocolVersion") != self.protocol_version:
            raise ResearchMCPError("The remote MCP protocol version is unsupported.")
        self.rpc("notifications/initialized", {}, notification=True)

    def list_tools(self):
        definitions, cursor, seen = [], None, set()
        for _ in range(5):
            result = self.rpc("tools/list", {"cursor": cursor} if cursor else {})
            tools = result.get("tools")
            if not isinstance(tools, list) or len(tools) + len(definitions) > 50:
                raise ResearchMCPError(
                    "The remote tool catalogue exceeds the supported tool limit."
                )
            definitions.extend(normalize_definition(tool) for tool in tools)
            cursor = result.get("nextCursor")
            if cursor is None:
                break
            if (
                not isinstance(cursor, str)
                or not 1 <= len(cursor) <= 2048
                or cursor in seen
            ):
                raise ResearchMCPError("The remote catalogue continuation is invalid.")
            seen.add(cursor)
        else:
            raise ResearchMCPError("The remote catalogue exceeds its page limit.")
        if len({tool["name"] for tool in definitions}) != len(definitions):
            raise ResearchMCPError(
                "The remote tool catalogue contains duplicate names."
            )
        return definitions

    def call_tool(self, name, arguments):
        result = self.rpc(
            "tools/call",
            {"name": name, "arguments": arguments},
            max_bytes=MAX_TOOL_BYTES,
        )
        if result.get("isError", False) is not False:
            raise ResearchMCPError("The approved remote tool returned an error.")
        content = result.get("content", [])
        structured = result.get("structuredContent")
        if (
            not isinstance(content, list)
            or len(content) > 20
            or (structured is not None and not isinstance(structured, dict))
        ):
            raise ResearchMCPError(
                "The approved remote tool returned unsupported content."
            )
        for entry in content:
            if (
                not isinstance(entry, dict)
                or entry.get("type") != "text"
                or not isinstance(entry.get("text"), str)
            ):
                raise ResearchMCPError(
                    "Remote resource links, attachments and nontext content are unsupported."
                )
        value = {
            "data": {
                "tool": name,
                "content": [
                    {"type": "text", "text": entry["text"]} for entry in content
                ],
                "structured_content": structured,
            },
            "provenance": {"content_trust": "untrusted_remote_content"},
        }
        validate_output_storage(value, max_bytes=MAX_TOOL_BYTES)
        return value


@contextmanager
def research_mcp_connection(
    *, endpoint, credential=None, seconds=15, protocol_version=PROTOCOL_VERSION
):
    # Validate stored state again; database history never authorizes another URL.
    ResearchConnectorFields.exact_https_endpoint(endpoint)
    if not 0 < seconds <= 15:
        raise ResearchMCPError("The approved MCP operation deadline elapsed.")
    with outbound_deadline(seconds):
        with build_safe_http_client(
            timeout=httpx.Timeout(seconds),
            allow_private_network=False,
            headers={"Accept-Encoding": "identity"},
            connector="research_mcp",
        ) as client:
            session = ResearchMCPClient(
                client,
                endpoint=endpoint,
                credential=credential,
                protocol_version=protocol_version,
            )
            session.initialize()
            yield session
