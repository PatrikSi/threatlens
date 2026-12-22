from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack
from http.cookiejar import CookieJar, DefaultCookiePolicy
from ipaddress import IPv6Address, ip_address
from typing import Any
from urllib.parse import urljoin

import httpcore
import httpx
import socket
from httpx._config import DEFAULT_LIMITS, Limits, create_ssl_context

from app.core.config import get_settings
from app.core.connector_origins import HTTPConnector, connector_address_allowed, http_connector_allowed
from app.services.url_utils import ensure_runtime_fetchable_url, resolve_runtime_allowed_ips
from app.services.outbound_deadline import check_outbound_deadline, remaining_timeout

REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
SAFE_FETCH_REQUEST_GUARD_EXTENSION = "threatlens_request_guard"


class SafeFetchError(RuntimeError):
    pass


class UnsafeTargetError(SafeFetchError):
    pass


class RedirectError(SafeFetchError):
    pass


class _GuardedSyncByteStream(httpx.SyncByteStream):
    def __init__(self, stream: httpx.SyncByteStream, guard_stack: ExitStack) -> None:
        self._stream = stream
        self._guard_stack = guard_stack
        self._closed = False

    def __iter__(self) -> Iterator[bytes]:
        yield from self._stream

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._stream.close()
        finally:
            self._guard_stack.close()


class _PinnedSyncBackend(httpcore.NetworkBackend):
    def __init__(
        self, *, allow_private_network: bool, private_network_only: bool = False,
        connector: HTTPConnector | None = None,
    ) -> None:
        self._allow_private_network = allow_private_network
        self._private_network_only = private_network_only
        self._connector = connector
        self._backend = httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: httpcore.SOCKET_OPTION | list[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.NetworkStream:
        candidates = resolve_runtime_allowed_ips(host, allow_private_network=self._allow_private_network)
        if self._connector is not None:
            candidates = [candidate for candidate in candidates if connector_address_allowed(candidate)]
        if self._private_network_only:
            candidates = [candidate for candidate in candidates if _is_nonpublic_unicast(candidate)]
        if not candidates:
            raise UnsafeTargetError("URL is not allowed for outbound fetch")

        last_error: Exception | None = None
        for candidate in candidates:
            try:
                stream = self._backend.connect_tcp(
                    host=candidate,
                    port=port,
                    timeout=remaining_timeout(timeout),
                    local_address=local_address,
                    socket_options=socket_options,
                )
                try:
                    check_outbound_deadline()
                except BaseException:
                    stream.close()
                    raise
                return _DeadlineSyncStream(stream)
            except Exception as exc:  # pragma: no cover - exercised via caller-visible failures
                last_error = exc

        assert last_error is not None
        raise last_error

    def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: httpcore.SOCKET_OPTION | list[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.NetworkStream:
        return self._backend.connect_unix_socket(path=path, timeout=timeout, socket_options=socket_options)

    def sleep(self, seconds: float) -> None:
        self._backend.sleep(remaining_timeout(seconds))
        check_outbound_deadline()


def _is_nonpublic_unicast(candidate: str) -> bool:
    """Constrain opted-in plaintext destinations using the pinned IP itself."""
    address = ip_address(candidate)
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if address.is_loopback:
        return True
    # Shared address space can serve internal endpoints too. Merely checking
    # is_private would omit it; multicast/unspecified/reserved are never targets.
    return not (
        address.is_global or address.is_multicast or address.is_unspecified
        or address.is_reserved
    )


class _DeadlineSyncStream(httpcore.NetworkStream):
    """Clamp every socket operation, including successive header reads."""

    def __init__(self, stream: httpcore.NetworkStream) -> None:
        self._stream = stream

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        data = self._stream.read(max_bytes, timeout=remaining_timeout(timeout))
        check_outbound_deadline()
        return data

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        # httpcore.SyncStream.write resets its timeout on every partial send.
        # sendall's timeout covers the complete operation, also for SSLSocket.
        sock = self._stream.get_extra_info("socket")
        if sock is None:
            self._stream.write(buffer, timeout=remaining_timeout(timeout))
        else:
            try:
                sock.settimeout(remaining_timeout(timeout))
                sock.sendall(buffer)
            except socket.timeout as exc:
                raise httpcore.WriteTimeout(str(exc)) from exc
            except OSError as exc:
                raise httpcore.WriteError(str(exc)) from exc
        check_outbound_deadline()

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        try:
            stream = self._stream.start_tls(
                ssl_context, server_hostname=server_hostname, timeout=remaining_timeout(timeout)
            )
            self._stream = stream
            check_outbound_deadline()
        except BaseException:
            self.close()
            raise
        return self

    def close(self) -> None:
        self._stream.close()

    def get_extra_info(self, info: str) -> Any:
        return self._stream.get_extra_info(info)


class SafeHTTPTransport(httpx.HTTPTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self._connector is not None and not http_connector_allowed(
            get_settings().outbound_connector_origins_json, self._connector, str(request.url),
        ):
            raise UnsafeTargetError("Connector blocked by the server destination policy")
        timeouts = request.extensions.get("timeout", {})
        request.extensions["timeout"] = {
            key: remaining_timeout(timeouts.get(key))
            for key in ("connect", "read", "write", "pool")
        }
        return super().handle_request(request)

    def __init__(
        self,
        *,
        allow_private_network: bool,
        private_network_only: bool = False,
        connector: HTTPConnector | None = None,
        verify: bool = True,
        cert=None,
        trust_env: bool = True,
        http1: bool = True,
        http2: bool = False,
        limits: Limits = DEFAULT_LIMITS,
        local_address: str | None = None,
        retries: int = 0,
        socket_options=None,
    ) -> None:
        self._connector = connector
        ssl_context = create_ssl_context(verify=verify, cert=cert, trust_env=trust_env)
        self._pool = httpcore.ConnectionPool(
            ssl_context=ssl_context,
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            http1=http1,
            http2=http2,
            local_address=local_address,
            retries=retries,
            socket_options=socket_options,
            network_backend=_PinnedSyncBackend(
                allow_private_network=allow_private_network,
                private_network_only=private_network_only,
                connector=connector,
            ),
        )


def build_safe_http_client(
    *,
    timeout: httpx.Timeout,
    headers: dict[str, str] | None = None,
    allow_private_network: bool = False,
    private_network_only: bool = False,
    connector: HTTPConnector | None = None,
) -> httpx.Client:
    transport = SafeHTTPTransport(
        allow_private_network=allow_private_network,
        private_network_only=private_network_only,
        connector=connector,
    )
    # A connector's remote peer may not expand the configured credentials
    # by installing cookies for later redirects or MCP transport requests.
    cookies = CookieJar(policy=DefaultCookiePolicy(allowed_domains=())) if connector else None
    return httpx.Client(
        trust_env=False,
        cookies=cookies,
        timeout=timeout,
        headers={"Accept-Encoding": "gzip, deflate, identity", **(headers or {})},
        transport=transport,
    )


def safe_get_with_redirects(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    allow_private_network: bool = False,
    max_redirects: int = 5,
) -> httpx.Response:
    current_url = url
    redirects = 0

    while True:
        check_outbound_deadline()
        _ensure_target(current_url, allow_private_network)
        response = client.get(current_url, headers=headers, follow_redirects=False)
        if response.status_code not in REDIRECT_STATUS_CODES:
            return response

        location = response.headers.get("location")
        response.close()
        if not location:
            raise RedirectError("Redirect missing location header")

        redirects += 1
        if redirects > max_redirects:
            raise RedirectError("Too many redirects")

        current_url = urljoin(current_url, location)


def safe_stream_with_redirects(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    allow_private_network: bool = False,
    max_redirects: int = 5,
    request_context: Callable[[str], AbstractContextManager[Any]] | None = None,
) -> httpx.Response:
    current_url = url
    redirects = 0
    current_method = method.upper()

    while True:
        check_outbound_deadline()
        _ensure_target(current_url, allow_private_network)
        guard_stack = ExitStack()
        request_guard = None
        if request_context is not None:
            request_guard = guard_stack.enter_context(request_context(current_url))
        try:
            check_outbound_deadline()
            request = client.build_request(current_method, current_url, headers=headers)
            response = client.send(request, stream=True, follow_redirects=False)
        except BaseException:
            guard_stack.close()
            raise
        if response.status_code not in REDIRECT_STATUS_CODES:
            if request_context is None:
                return response
            if response.is_closed:
                guard_stack.close()
                response.extensions[SAFE_FETCH_REQUEST_GUARD_EXTENSION] = None
                return response
            try:
                response.stream = _GuardedSyncByteStream(response.stream, guard_stack)
                response.extensions[SAFE_FETCH_REQUEST_GUARD_EXTENSION] = request_guard
            except BaseException:
                try:
                    response.close()
                finally:
                    guard_stack.close()
                raise
            return response

        try:
            location = response.headers.get("location")
            response.close()
        finally:
            guard_stack.close()
        if not location:
            raise RedirectError("Redirect missing location header")

        redirects += 1
        if redirects > max_redirects:
            raise RedirectError("Too many redirects")

        current_url = urljoin(current_url, location)
        if response.status_code == 303 and current_method != "HEAD":
            current_method = "GET"


def safe_fetch_request_guard(response: httpx.Response) -> object | None:
    extensions = getattr(response, "extensions", None)
    if not isinstance(extensions, dict):
        return None
    return extensions.get(SAFE_FETCH_REQUEST_GUARD_EXTENSION)


def _ensure_target(url: str, allow_private_network: bool) -> None:
    try:
        ensure_runtime_fetchable_url(url, allow_private_network=allow_private_network)
    except ValueError as exc:
        raise UnsafeTargetError("URL is not allowed for outbound fetch") from exc
