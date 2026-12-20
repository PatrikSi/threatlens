"""Keep private API data out of HTTP caches without buffering response bodies."""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class PrivateResponseCachePolicyMiddleware:
    """All backend HTTP responses are private, including admission failures.

    Public immutable assets are served by nginx, outside this application. Set
    the policy on the ASGI response-start event so streaming exports, MCP and
    preflight/redirect/error responses receive the same guarantee. Do not retain
    or inspect the response body and do not alter transfer deadlines.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def private_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                # Replace every spelling/duplicate; a downstream public/max-age
                # directive must not weaken the application's private default.
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"cache-control"
                ]
                message = {
                    **message,
                    "headers": [*headers, (b"cache-control", b"no-store")],
                }
            await send(message)

        await self.app(scope, receive, private_send)
