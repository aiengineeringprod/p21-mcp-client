"""Run execution: sessions, discovery, the agent graph, deadlines, cancellation and durable trace events.

A run executes as one background task. Its MCP sessions are opened and closed inside that task so
anyio cancel scopes stay balanced. Every state change is persisted before the next step, so a restart
can see what was in flight.
"""

import asyncio
import hashlib
import json
import logging
from contextlib import AsyncExitStack
from time import perf_counter
from typing import Any
from uuid import UUID

from langchain_core.messages import HumanMessage

from .agent.gateway import RunContext, ToolGateway
from .agent.graph import build_graph
from .agent.planner import Planner
from .config import Settings
from .contracts import POLICY_VERSION, DomainError, RunRequest, ServerError, ServerView, ToolCatalog, ToolView
from .mcp.connection import open_session
from .mcp.discovery import discover_tools
from .mcp.registry import ServerConfig
from .policy import ToolRecord
from .store import RunStore
from .telemetry import run_seconds, runs_total, tracer

logger = logging.getLogger("p21")


def request_hash(request: RunRequest) -> str:
    canonical = json.dumps(request.model_dump(exclude={"tenant_id", "caller_id"}), sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def scoped_servers(settings: Settings, names: list[str]) -> list[ServerConfig]:
    if not names:
        return list(settings.servers)
    known = {server.name: server for server in settings.servers}
    unknown = [name for name in names if name not in known]
    if unknown:
        raise DomainError(422, "SERVER_NOT_CONFIGURED", "One or more requested servers are not configured")
    return [known[name] for name in dict.fromkeys(names)]


def tool_view(record: ToolRecord) -> ToolView:
    return ToolView(
        server=record.server,
        name=record.name,
        title=record.title,
        description=record.description,
        read_only=record.read_only,
        allowed=record.allowed,
        quarantined=record.quarantined,
        reasons=list(record.reasons),
        input_schema=record.input_schema,
    )


async def discover_catalog(settings: Settings, names: list[str]) -> ToolCatalog:
    """Connect to each in-scope server, list its tools, and classify them. Failures are reported per server."""
    tools: list[ToolView] = []
    errors: list[ServerError] = []
    for config in scoped_servers(settings, names):
        try:
            async with open_session(config) as session:
                records = await discover_tools(config, session)
            tools.extend(tool_view(record) for record in records)
        except Exception as failure:  # one unreachable server must not hide the others
            logger.warning("discovery_failed server=%s type=%s", config.name, type(failure).__name__)
            errors.append(
                ServerError(
                    server=config.name, code="DEPENDENCY_UNAVAILABLE", message="Server did not complete discovery"
                )
            )
    return ToolCatalog(policy_version=POLICY_VERSION, tools=tools, server_errors=errors)


def server_views(settings: Settings) -> list[ServerView]:
    return [
        ServerView(name=s.name, transport=s.transport, endpoint=s.endpoint(), allowed_tools=list(s.allow))
        for s in settings.servers
    ]


class RunManager:
    def __init__(self, *, store: RunStore, settings: Settings, planner: Planner):
        self._store = store
        self._settings = settings
        self._planner = planner
        self._tasks: dict[UUID, asyncio.Task[None]] = {}

    @property
    def active(self) -> int:
        return len(self._tasks)

    def submit(self, run: dict[str, Any], tenant_id: str, caller_id: str, request: RunRequest) -> None:
        if self.active >= self._settings.max_concurrent_runs:
            raise DomainError(429, "RATE_LIMITED", "Too many runs are active. Retry after one finishes")
        run_id = UUID(run["id"])
        task = asyncio.create_task(self._execute(run_id, tenant_id, caller_id, request), name=f"run-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))

    def cancel(self, run_id: UUID) -> bool:
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return False
        task.cancel()
        return True

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute(self, run_id: UUID, tenant_id: str, caller_id: str, request: RunRequest) -> None:
        status, answer, error, steps = "failed", "", None, 0
        started = perf_counter()

        async def emit(kind: str, payload: dict[str, Any]) -> None:
            await self._store.add_event(run_id, kind, payload)

        async def audit(action: str, resource: str, outcome: str, detail: dict[str, Any]) -> None:
            await self._store.add_audit(
                tenant_id=tenant_id,
                caller_id=caller_id,
                action=action,
                resource=resource,
                outcome=outcome,
                policy_version=POLICY_VERSION,
                detail=detail,
            )

        # Wall-clock deadline, checked directly. SDK cancellation during discovery can surface as an ordinary
        # exception, so the handlers below ask the clock rather than trusting the exception type.
        deadline_at = started + request.deadline_seconds

        def expired() -> bool:
            return perf_counter() >= deadline_at

        with tracer.start_as_current_span("p21.run") as span:
            span.set_attribute("p21.run_id", str(run_id))
            try:
                await self._store.set_status(run_id, "running")
                await emit(
                    "run_started",
                    {
                        "planner": self._planner.name,
                        "max_steps": request.max_steps,
                        "deadline_seconds": request.deadline_seconds,
                    },
                )
                async with asyncio.timeout(request.deadline_seconds):
                    async with AsyncExitStack() as stack:
                        sessions, tools = await self._open_scope(stack, request.servers, emit)
                        gateway = ToolGateway(
                            tools=tools,
                            sessions=sessions,
                            context=RunContext(
                                tenant_id,
                                caller_id,
                                POLICY_VERSION,
                                self._settings.tool_timeout_seconds,
                                self._settings.tool_max_retries,
                            ),
                            emit=emit,
                            audit=audit,
                        )
                        graph = build_graph(self._planner, gateway, emit)
                        state = await graph.ainvoke(
                            {
                                "messages": [HumanMessage(content=request.goal)],
                                "steps": 0,
                                "max_steps": request.max_steps,
                                "status": "running",
                                "final_answer": "",
                            },
                            config={"recursion_limit": 2 * request.max_steps + 6},
                        )
                        steps = state["steps"]
                        answer = state["final_answer"]
                        status = "completed" if state["status"] == "answered" else "budget_exhausted"
                        await emit("final_answer", {"status": status, "steps": steps})
            except TimeoutError:
                status, error = "timed_out", "RUN_DEADLINE_EXCEEDED"
            except asyncio.CancelledError:
                status, error = "cancelled", "RUN_CANCELLED"
            except DomainError as failure:
                status, error = ("timed_out", "RUN_DEADLINE_EXCEEDED") if expired() else ("failed", failure.code)
            except Exception as failure:  # never leak internals into the trace or the response
                logger.error("run_failed run_id=%s type=%s", run_id, type(failure).__name__)
                if expired():
                    status, error = "timed_out", "RUN_DEADLINE_EXCEEDED"
                else:
                    status, error = "failed", "INTERNAL_FAILURE"
            finally:
                span.set_attribute("p21.status", status)
                await self._finish(run_id, status, answer, error, steps, tenant_id, caller_id, started)

    async def _open_scope(self, stack: AsyncExitStack, names: list[str], emit):
        sessions = {}
        tools: dict[str, ToolRecord] = {}
        for config in scoped_servers(self._settings, names):
            try:
                session = await stack.enter_async_context(open_session(config))
                records = await discover_tools(config, session)
            except Exception as failure:
                await emit("server_unavailable", {"server": config.name, "error_type": type(failure).__name__})
                continue
            sessions[config.name] = session
            for record in records:
                tools[record.qualified] = record
            await emit(
                "discovery",
                {
                    "server": config.name,
                    "offered": [r.name for r in records if r.offered],
                    "denied": [r.name for r in records if not r.allowed],
                    "quarantined": [r.name for r in records if r.quarantined],
                },
            )
        if not sessions:
            raise DomainError(503, "DEPENDENCY_UNAVAILABLE", "No configured MCP server could be reached")
        return sessions, tools

    async def _finish(self, run_id, status, answer, error, steps, tenant_id, caller_id, started) -> None:
        # Shielded from a second cancellation: the terminal state must be recorded.
        await asyncio.shield(self._store.set_status(run_id, status, final_answer=answer, error_code=error, steps=steps))
        await asyncio.shield(self._store.add_event(run_id, "run_finished", {"status": status, "error_code": error}))
        await asyncio.shield(
            self._store.add_audit(
                tenant_id=tenant_id,
                caller_id=caller_id,
                action="run.finish",
                resource=str(run_id),
                outcome=status,
                policy_version=POLICY_VERSION,
                detail={"error_code": error, "steps": steps},
            )
        )
        runs_total.labels(status).inc()
        run_seconds.observe(perf_counter() - started)
