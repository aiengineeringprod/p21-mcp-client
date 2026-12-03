"""stdio transport: the client launches the server as a child process and speaks JSON-RPC on its pipes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .registry import ServerConfig


@asynccontextmanager
async def open_stdio_session(config: ServerConfig) -> AsyncIterator[ClientSession]:
    if config.transport != "stdio" or not config.command:
        raise ValueError("open_stdio_session needs a stdio server configuration")
    # Only the SDK's default environment is inherited. Configured secrets are not passed to children.
    params = StdioServerParameters(command=config.command, args=config.args, cwd=config.cwd)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session
