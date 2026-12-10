"""Remote MCP server for personal projects.

Run with `uv run bot-house`. Configuration (environment variables):

    MCP_HOST            interface to bind (default 127.0.0.1; keep it behind a TLS proxy)
    MCP_PORT            port (default 8000)
    MCP_AUTH_TOKEN      bearer token required on every request; mandatory unless bound to loopback
    MCP_ALLOWED_HOSTS   comma-separated Host headers to accept, e.g. "mcp.example.com"
    ORCHESTRATION_DIR   folder of orchestration docs (default: ./orchestration in this repo)
"""

from __future__ import annotations

import hmac
import os
import sys

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class BearerAuth:
    """ASGI middleware: reject HTTP requests without `Authorization: Bearer <token>`."""

    def __init__(self, app, token: str):
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            supplied = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(supplied, self.expected):
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"www-authenticate", b'Bearer realm="mcp"'),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.app(scope, receive, send)


def build_app(host: str, token: str | None):
    from mcp.server import MCPServer
    from mcp.server.transport_security import TransportSecuritySettings

    from . import orchestration

    mcp = MCPServer("personal-projects", instructions=orchestration.INSTRUCTIONS)
    orchestration.register(mcp, orchestration.DocStore())
    # Register further personal-project tools on `mcp` here.

    allowed = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    security = None
    if allowed:
        security = TransportSecuritySettings(
            allowed_hosts=allowed + ["127.0.0.1:*", "localhost:*"],
            allowed_origins=[f"https://{h}" for h in allowed],
        )

    app = mcp.streamable_http_app(transport_security=security, host=host)
    return BearerAuth(app, token) if token else app


def main() -> None:
    import uvicorn

    host = os.environ.get("MCP_HOST", "127.0.0.1")
    port = int(os.environ.get("MCP_PORT", "8000"))
    token = os.environ.get("MCP_AUTH_TOKEN") or None

    if token is None and host not in LOOPBACK:
        sys.exit("Refusing to listen on a non-loopback address without MCP_AUTH_TOKEN set.")
    if token is None:
        print("Warning: MCP_AUTH_TOKEN is not set; serving without auth on loopback only.", file=sys.stderr)

    uvicorn.run(build_app(host, token), host=host, port=port, proxy_headers=True)
