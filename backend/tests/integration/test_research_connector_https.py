"""Real TLS/MCP fixture; synthetic DNS pins only its explicit loopback target."""

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import ssl
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import pytest
import httpx

from app.services import research_mcp_client, safe_fetch, url_utils
from tests.unit.test_research_mcp_client import DEFINITION


@pytest.fixture
def tls_mcp_peer(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    identity = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "approved.example")])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(identity)
        .issuer_name(identity)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("approved.example")]),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    certificate_path, key_path = tmp_path / "peer.pem", tmp_path / "peer-key.pem"
    certificate_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    key_path.chmod(0o600)
    seen = []

    class Peer(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((dict(self.headers), request))
            method = request["method"]
            version = self.headers["MCP-Protocol-Version"]
            if method == "notifications/initialized":
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if method == "initialize":
                result = {"protocolVersion": version, "capabilities": {"tools": {}}}
            elif method == "tools/list":
                result = {"tools": [DEFINITION]}
            elif method == "tools/call":
                result = {
                    "content": [
                        {"type": "text", "text": "Real TLS synthetic evidence."}
                    ],
                    "isError": False,
                }
            else:
                raise AssertionError("Unexpected outbound MCP method")
            if version == research_mcp_client.PROTOCOL_VERSION:
                result["resultType"] = "complete"
            body = json.dumps(
                {"jsonrpc": "2.0", "id": request["id"], "result": result}
            ).encode()
            self.send_response(200)
            self.send_header("Set-Cookie", "unapproved=1; Path=/; Secure")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Peer)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certificate_path, key_path)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    # The fixture does not grant private-network access in product settings.
    # Only its DNS preflight and pinned connection address are substituted.
    monkeypatch.setattr(
        url_utils,
        "resolve_hostname_ips",
        lambda host: (
            {ipaddress.ip_address("93.184.216.34")}
            if host == "approved.example"
            else set()
        ),
    )
    monkeypatch.setattr(
        safe_fetch,
        "resolve_runtime_allowed_ips",
        lambda host, **kwargs: ["127.0.0.1"] if host == "approved.example" else [],
    )
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate_path))
    try:
        yield f"https://approved.example:{server.server_port}/mcp", seen
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


@pytest.mark.parametrize("version", ["2026-07-28", "2025-11-25"])
def test_real_tls_peer_supports_explicit_protocol_without_fallback(
    tls_mcp_peer, version
):
    endpoint, seen = tls_mcp_peer
    with research_mcp_client.research_mcp_connection(
        endpoint=endpoint,
        credential="synthetic-remote-bearer",
        protocol_version=version,
        seconds=3,
    ) as client:
        assert client.list_tools() == [DEFINITION]
        result = client.call_tool("lookup", {"q": "defensive test"})
    assert result["data"]["content"][0]["text"] == "Real TLS synthetic evidence."
    methods = [request["method"] for _, request in seen]
    assert methods == (
        ["tools/list", "tools/call"]
        if version == "2026-07-28"
        else ["initialize", "notifications/initialized", "tools/list", "tools/call"]
    )
    assert all("Cookie" not in headers for headers, _ in seen)
    assert all(
        headers["Authorization"] == "Bearer synthetic-remote-bearer"
        for headers, _ in seen
    )


def test_real_tls_hostname_mismatch_prevents_any_mcp_request(tls_mcp_peer, monkeypatch):
    endpoint, seen = tls_mcp_peer
    monkeypatch.setattr(
        url_utils,
        "resolve_hostname_ips",
        lambda host: {ipaddress.ip_address("93.184.216.34")},
    )
    monkeypatch.setattr(
        safe_fetch, "resolve_runtime_allowed_ips", lambda host, **kwargs: ["127.0.0.1"]
    )
    with pytest.raises(httpx.HTTPError):
        with research_mcp_client.research_mcp_connection(
            endpoint=endpoint.replace("approved.example", "wrong.example"), seconds=3
        ) as client:
            client.list_tools()
    assert seen == []
