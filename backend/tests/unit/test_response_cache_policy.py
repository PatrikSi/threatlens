from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.testclient import TestClient

from app.core.api_errors import install_api_error_handlers
from app.core.response_cache_policy import PrivateResponseCachePolicyMiddleware


@pytest.mark.parametrize("status", [200, 201, 204, 301, 304, 400, 401, 403, 404, 422, 429, 500, 503])
def test_response_start_replaces_conflicting_headers_without_buffering_body(status):
    first = {"type": "http.response.body", "body": b"first", "more_body": True}
    last = {"type": "http.response.body", "body": b"last", "more_body": False}
    emitted = []

    async def downstream(scope, receive, send):
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"Cache-Control", b"public, max-age=3600"),
            (b"cache-control", b"private"),
            (b"x-request-id", b"retained"),
        ]})
        await send(first)
        assert emitted[-1] is first
        await send(last)

    async def receive():
        return {"type": "http.disconnect"}

    async def send(message):
        emitted.append(message)

    asyncio.run(PrivateResponseCachePolicyMiddleware(downstream)({"type": "http"}, receive, send))
    assert emitted[0]["status"] == status
    assert emitted[0]["headers"] == [(b"x-request-id", b"retained"), (b"cache-control", b"no-store")]
    assert emitted[1] is first and emitted[2] is last


def test_non_http_scope_is_unchanged():
    scope = {"type": "lifespan"}
    seen = []

    async def downstream(actual, receive, send):
        seen.append((actual, receive, send))

    asyncio.run(PrivateResponseCachePolicyMiddleware(downstream)(scope, None, None))
    assert seen == [(scope, None, None)]


def test_real_error_stack_and_streaming_redirect_paths_are_private():
    application = FastAPI()
    install_api_error_handlers(application)
    application.add_middleware(PrivateResponseCachePolicyMiddleware)

    @application.get("/stream")
    def stream():
        return StreamingResponse(iter([b"one", b"two"]))

    @application.get("/redirect")
    def redirect():
        return RedirectResponse("/stream")

    @application.get("/boom")
    def boom():
        raise RuntimeError("synthetic private failure")

    @application.get("/forbidden")
    def forbidden():
        raise HTTPException(403)

    @application.get("/validate")
    def validate(count: int):
        return {"count": count}

    with TestClient(application, raise_server_exceptions=False) as client:
        for path, expected in (("/stream", 200), ("/redirect", 307), ("/boom", 500),
                               ("/forbidden", 403), ("/missing", 404), ("/validate?count=bad", 422)):
            result = client.get(path, follow_redirects=False)
            assert result.status_code == expected
            assert result.headers.get_list("cache-control") == ["no-store"]
        assert client.get("/stream").content == b"onetwo"
