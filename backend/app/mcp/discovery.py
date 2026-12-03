"""Capability discovery: page through a server's tools/list and classify each one through policy."""

from mcp import ClientSession

from ..policy import ToolRecord, evaluate_tool
from .registry import ServerConfig

MAX_PAGES = 20  # bounds a server that keeps returning cursors


async def discover_tools(config: ServerConfig, session: ClientSession) -> list[ToolRecord]:
    records: list[ToolRecord] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        page = await session.list_tools(cursor=cursor)
        records.extend(evaluate_tool(config, tool) for tool in page.tools)
        cursor = page.nextCursor
        if not cursor:
            return records
    raise RuntimeError("tools/list pagination did not terminate")
