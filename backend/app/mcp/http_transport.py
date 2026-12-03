"""Streamable HTTP transport: the client POSTs JSON-RPC to a single MCP endpoint and may receive SSE replies."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .registry import ServerConfig


@asynccontextmanager
async def open_http_session(config: ServerConfig, *, timeout_seconds: float = 10.0) -> AsyncIterator[ClientSession]:
    if config.transport != "streamable_http" or not config.url:
        raise ValueError("open_http_session needs a streamable_http server configuration")
    # Connect and write timeouts are short; the read timeout is long because SSE streams stay open.
    timeout = httpx.Timeout(timeout_seconds, read=300.0)
    async with httpx.AsyncClient(timeout=timeout) as http_client:
        async with streamable_http_client(config.url, http_client=http_client) as (read, write, _session_id):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
