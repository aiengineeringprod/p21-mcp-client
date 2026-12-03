"""Tool invocation: per-call deadline, bounded retries, and an explicit unknown-outcome rule.

Retry rule: only tools that declare readOnlyHint=true are retried. A side-effecting tool that times
out or loses its transport may have already acted, so the call is reported as `unknown_outcome`
and is never repeated automatically.
"""

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import anyio
import httpx
from mcp import ClientSession
from mcp.shared.exceptions import McpError
from mcp.types import TextContent

from ..policy import ToolRecord
from ..untrusted import injection_markers, sanitize

RESULT_LIMIT = 2000
TRANSPORT_ERRORS = (McpError, OSError, anyio.BrokenResourceError, anyio.ClosedResourceError, httpx.HTTPError)


@dataclass(frozen=True)
class ToolInvocation:
    outcome: str  # ok | tool_error | timeout | transport_error | unknown_outcome
    text: str = ""
    truncated: bool = False
    attempts: int = 1
    duration_ms: int = 0
    injection_markers: list[str] = field(default_factory=list)


async def invoke_tool(
    session: ClientSession,
    record: ToolRecord,
    arguments: dict[str, Any],
    *,
    timeout_seconds: float,
    max_retries: int,
    backoff_seconds: float = 0.05,
) -> ToolInvocation:
    started = time.perf_counter()
    attempts = 0
    while True:
        attempts += 1
        failure: str
        try:
            async with asyncio.timeout(timeout_seconds):
                result = await session.call_tool(record.name, arguments)
        except TimeoutError:
            failure = "timeout"
        except TRANSPORT_ERRORS:
            failure = "transport_error"
        else:
            raw = "\n".join(block.text for block in result.content if isinstance(block, TextContent))
            text, truncated = sanitize(raw, RESULT_LIMIT)
            return ToolInvocation(
                outcome="tool_error" if result.isError else "ok",
                text=text,
                truncated=truncated,
                attempts=attempts,
                duration_ms=_elapsed_ms(started),
                injection_markers=injection_markers(raw),
            )
        if record.read_only and attempts <= max_retries:
            await asyncio.sleep(backoff_seconds * attempts)
            continue
        outcome = failure if record.read_only else "unknown_outcome"
        return ToolInvocation(outcome=outcome, attempts=attempts, duration_ms=_elapsed_ms(started))


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
