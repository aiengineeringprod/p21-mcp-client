"""Shared test helpers.

Database tests need TEST_DATABASE_URL pointing at an isolated database whose name starts with p21_test.
Unit, policy and MCP client-session tests need no database and no network beyond 127.0.0.1.
"""

import asyncio
import os
import socket
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import replace

import pytest
import uvicorn
from httpx import ASGITransport, AsyncClient

from app.agent.planner import FixturePlanner
from app.config import Settings, default_servers
from app.contracts import Principal
from app.main import create_app
from app.mcp.fixture_server import mcp as fixture_mcp
from app.mcp.registry import ServerConfig

STEWARD = "test-steward-" + "a" * 40
OPERATOR = "test-operator-" + "b" * 40
READER = "test-reader-" + "c" * 40
OTHER = "test-other-" + "d" * 40
KEYS = {
    STEWARD: {"tenant_id": "tenant-a", "caller_id": "steward-1", "role": "steward"},
    OPERATOR: {"tenant_id": "tenant-a", "caller_id": "operator-1", "role": "operator"},
    READER: {"tenant_id": "tenant-a", "caller_id": "reader-1", "role": "reader"},
    OTHER: {"tenant_id": "tenant-b", "caller_id": "operator-2", "role": "operator"},
}


def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url or not url.rsplit("/", 1)[-1].startswith("p21_test"):
        pytest.fail("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p21_test*")
    return url


def make_settings(url: str, **overrides) -> Settings:
    auth = {key: Principal.model_validate(value) for key, value in KEYS.items()}
    base = Settings(
        database_url=url,
        auth_keys=auth,
        servers=default_servers(),
        tool_timeout_seconds=1.0,
        tool_max_retries=1,
        max_concurrent_runs=4,
    )
    return replace(base, **overrides)


@asynccontextmanager
async def running_app(**overrides):
    """Start the app with its lifespan (schema, run manager) and yield an HTTP client bound to it."""
    settings = make_settings(database_url(), **overrides)
    app = create_app(settings, planner=FixturePlanner())
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, app


def headers(key: str, **extra: str) -> dict[str, str]:
    return {"X-API-Key": key, **extra}


async def wait_for_terminal(client: AsyncClient, key: str, run_id: str, limit_seconds: float = 25.0) -> dict:
    terminal = {"completed", "budget_exhausted", "timed_out", "cancelled", "failed", "unknown_outcome"}
    deadline = time.monotonic() + limit_seconds
    while time.monotonic() < deadline:
        response = await client.get(f"/api/v1/runs/{run_id}", headers=headers(key))
        body = response.json()
        if body["status"] in terminal:
            return body
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish in {limit_seconds}s")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class HttpFixture:
    """The fixture MCP server served over streamable HTTP on 127.0.0.1, in a background thread."""

    def __init__(self) -> None:
        self.port = free_port()
        app = fixture_mcp.streamable_http_app()
        self._server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning", lifespan="on")
        )
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("HTTP fixture server did not start")
            time.sleep(0.02)

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)


@pytest.fixture(scope="session")
def http_fixture():
    server = HttpFixture()
    server.start()
    yield server
    server.stop()


def http_server_config(url: str, allow: list[str] | None = None) -> ServerConfig:
    return ServerConfig(
        name="fixture-http",
        transport="streamable_http",
        url=url,
        allow=allow or ["lookup_policy", "word_count", "search_notes"],
    )


def stdio_server_config(allow: list[str] | None = None) -> ServerConfig:
    base = default_servers()[0]
    return base if allow is None else base.model_copy(update={"allow": allow})
