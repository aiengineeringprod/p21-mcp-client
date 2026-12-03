"""Chooses the transport for a configured server. Callers never branch on transport themselves."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import ClientSession

from .http_transport import open_http_session
from .registry import ServerConfig
from .stdio_transport import open_stdio_session


@asynccontextmanager
async def open_session(config: ServerConfig) -> AsyncIterator[ClientSession]:
    if config.transport == "stdio":
        async with open_stdio_session(config) as session:
            yield session
    else:
        async with open_http_session(config) as session:
            yield session
