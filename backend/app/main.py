"""FastAPI entry point: authentication, roles, tenant scope, routes and OpenAPI metadata."""

import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .agent.planner import AzurePlanner, FixturePlanner, Planner
from .config import Settings
from .contracts import (
    API_VERSION,
    POLICY_VERSION,
    READ_ROLES,
    RUN_ROLES,
    TERMINAL_STATUSES,
    AuditEventView,
    DomainError,
    ErrorResponse,
    Principal,
    RunDetail,
    RunRequest,
    RunView,
    ServerView,
    SessionView,
    ToolCatalog,
)
from .db import create_engine_for, database_ready, initialize_schema
from .runs import RunManager, discover_catalog, request_hash, scoped_servers, server_views
from .store import RunStore
from .telemetry import configure_tracing

logger = logging.getLogger("p21")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "runs": "runs.py",
    "gateway": "agent/gateway.py",
    "graph": "agent/graph.py",
    "planner": "agent/planner.py",
    "policy": "policy.py",
    "untrusted": "untrusted.py",
    "discovery": "mcp/discovery.py",
    "invocation": "mcp/invocation.py",
    "stdio": "mcp/stdio_transport.py",
    "http": "mcp/http_transport.py",
    "fixture": "mcp/fixture_server.py",
    "api": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
OptionalIdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$"),
]


def require_reader(principal: Principal) -> None:
    if principal.role not in READ_ROLES:
        raise DomainError(403, "ROLE_REQUIRED", "This action requires a valid role")


def require_runner(principal: Principal) -> None:
    if principal.role not in RUN_ROLES:
        raise DomainError(403, "ROLE_REQUIRED", "Starting or cancelling runs requires operator or steward role")


def check_identity(body_tenant: str | None, body_caller: str | None, principal: Principal) -> None:
    if (body_tenant and body_tenant != principal.tenant_id) or (body_caller and body_caller != principal.caller_id):
        raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")


def build_planner(settings: Settings) -> Planner:
    if settings.provider == "azure":
        return AzurePlanner(
            endpoint=settings.azure_endpoint,
            deployment=settings.azure_chat_deployment,
            api_version=settings.azure_api_version,
            api_key=settings.azure_api_key,
        )
    return FixturePlanner()


def create_app(settings: Settings | None = None, planner: Planner | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        store = RunStore(engine)
        manager = RunManager(store=store, settings=configured, planner=planner or build_planner(configured))
        app.state.settings = configured
        app.state.engine = engine
        app.state.store = store
        app.state.manager = manager
        configure_tracing()
        try:
            await initialize_schema(engine)
            interrupted = await store.mark_interrupted_runs()
            if interrupted:
                logger.warning("runs_marked_unknown_outcome count=%s", interrupted)
            yield
        finally:
            await manager.shutdown()
            await engine.dispose()

    app = FastAPI(
        title="P21 | MCP Client",
        version=API_VERSION,
        description=(
            "A Model Context Protocol client built on the official Python SDK. It connects to MCP servers "
            "over stdio and streamable HTTP, discovers their tools, and lets a LangGraph agent call the "
            "allowlisted ones. Tool metadata and results are untrusted: they are sanitized, framed as data, "
            "scanned, and never allowed to change policy. Every request requires X-API-Key. The tenant and "
            "caller come from that credential. Runs are asynchronous: POST returns 202 and the run's trace "
            "is polled from the run resource. Tool calls have deadlines; only read-only tools are retried."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 503)},
        openapi_tags=[
            {"name": "Session", "description": "Who the credential is and what is configured."},
            {"name": "Tools", "description": "Discovery of MCP servers and the policy classification of their tools."},
            {"name": "Runs", "description": "Start, observe and cancel agent runs that call MCP tools."},
            {"name": "Audit", "description": "Tenant-scoped audit events for policy decisions and tool calls."},
            {"name": "Operations", "description": "Liveness, readiness, metrics and source pages."},
        ],
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data or injected text.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request: Request, exc: SQLAlchemyError):
        logger.error("database_error type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 503, "DEPENDENCY_UNAVAILABLE", "The database is unavailable")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": API_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database and MCP configuration readiness")
    async def ready(request: Request) -> dict[str, object]:
        await database_ready(request.app.state.engine)
        return {
            "status": "ready",
            "policy_version": POLICY_VERSION,
            "configured_servers": len(request.app.state.settings.servers),
            "model_provider": request.app.state.settings.provider,
        }

    @app.get("/metrics", tags=["Operations"], summary="Prometheus metrics")
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get(
        "/api/v1/session",
        tags=["Session"],
        summary="Identity and configuration for this credential",
        response_model=SessionView,
    )
    async def session(request: Request, principal: Identity) -> SessionView:
        settings: Settings = request.app.state.settings
        return SessionView(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            role=principal.role,
            servers=[server.name for server in settings.servers],
            policy_version=POLICY_VERSION,
            model_provider=settings.provider,
        )

    @app.get(
        "/api/v1/servers",
        tags=["Tools"],
        summary="Configured MCP servers and their allowlists",
        response_model=list[ServerView],
    )
    async def servers(request: Request, principal: Identity) -> list[ServerView]:
        require_reader(principal)
        return server_views(request.app.state.settings)

    @app.get(
        "/api/v1/tools",
        tags=["Tools"],
        summary="Discover tools on MCP servers and classify them through policy",
        description=(
            "Connects to each in-scope server, pages through tools/list, and reports whether each tool is "
            "allowed (on the allowlist), quarantined (its description contains instructions), or denied. "
            "Descriptions are sanitized and marked untrusted."
        ),
        response_model=ToolCatalog,
    )
    async def tools(
        request: Request, principal: Identity, server: Annotated[list[str] | None, Query()] = None
    ) -> ToolCatalog:
        require_reader(principal)
        return await discover_catalog(request.app.state.settings, server or [])

    @app.post(
        "/api/v1/runs",
        tags=["Runs"],
        status_code=202,
        summary="Start an agent run that may call MCP tools",
        description=(
            "Returns 202 with the queued run. Replaying the same Idempotency-Key and body returns 200 with the "
            "original run and starts nothing. Reusing a key with a different body returns 409. "
            "Poll GET /api/v1/runs/{run_id} for the trace."
        ),
        response_model=RunView,
        responses={200: {"model": RunView, "description": "Idempotent replay of an existing run"}},
    )
    async def create_run(
        request: Request,
        response: Response,
        body: RunRequest,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ) -> RunView:
        require_runner(principal)
        check_identity(body.tenant_id, body.caller_id, principal)
        settings: Settings = request.app.state.settings
        scoped_servers(settings, body.servers)  # rejects unknown names before anything is written
        store: RunStore = request.app.state.store
        run, created = await store.create_run(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            purpose=body.purpose,
            goal=body.goal,
            servers=list(dict.fromkeys(body.servers)),
            max_steps=body.max_steps,
            deadline_seconds=body.deadline_seconds,
            policy_version=POLICY_VERSION,
            request_hash=request_hash(body),
            idempotency_key=idempotency_key,
        )
        if not created:
            response.status_code = 200
            return RunView(**run)
        await store.add_audit(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            action="run.create",
            resource=run["id"],
            outcome="queued",
            policy_version=POLICY_VERSION,
            detail={"servers": body.servers, "max_steps": body.max_steps},
        )
        try:
            request.app.state.manager.submit(run, principal.tenant_id, principal.caller_id, body)
        except DomainError as failure:
            await store.set_status(UUID(run["id"]), "failed", error_code=failure.code)
            raise
        return RunView(**(await store.get_run(principal.tenant_id, UUID(run["id"]))))

    @app.get("/api/v1/runs", tags=["Runs"], summary="List recent runs for this tenant", response_model=list[RunView])
    async def list_runs(
        request: Request, principal: Identity, limit: Annotated[int, Query(ge=1, le=100)] = 25
    ) -> list[RunView]:
        require_reader(principal)
        store: RunStore = request.app.state.store
        return [RunView(**row) for row in await store.list_runs(principal.tenant_id, limit)]

    @app.get(
        "/api/v1/runs/{run_id}",
        tags=["Runs"],
        summary="Run state, final answer and ordered trace",
        response_model=RunDetail,
    )
    async def get_run(request: Request, run_id: UUID, principal: Identity) -> RunDetail:
        require_reader(principal)
        store: RunStore = request.app.state.store
        run = await store.get_run(principal.tenant_id, run_id)
        if run is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that ID exists for this tenant")
        events = await store.get_events(run_id)
        return RunDetail(**run, events=events)

    @app.post(
        "/api/v1/runs/{run_id}/cancel",
        tags=["Runs"],
        status_code=202,
        summary="Request cancellation of a running run",
        response_model=RunView,
        responses={409: {"model": ErrorResponse, "description": "Run is finished or not active here"}},
    )
    async def cancel_run(request: Request, run_id: UUID, principal: Identity) -> RunView:
        require_runner(principal)
        store: RunStore = request.app.state.store
        run = await store.get_run(principal.tenant_id, run_id)
        if run is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that ID exists for this tenant")
        if run["status"] in TERMINAL_STATUSES or not request.app.state.manager.cancel(run_id):
            raise DomainError(409, "RUN_NOT_CANCELLABLE", "The run is finished or is not active in this process")
        return RunView(**(await store.get_run(principal.tenant_id, run_id)))

    @app.get(
        "/api/v1/audit",
        tags=["Audit"],
        summary="Recent audit events for this tenant",
        response_model=list[AuditEventView],
    )
    async def audit(
        request: Request, principal: Identity, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[AuditEventView]:
        require_reader(principal)
        store: RunStore = request.app.state.store
        return [AuditEventView(**row) for row in await store.list_audit(principal.tenant_id, limit)]

    @app.get(
        "/api/v1/code/{module}",
        tags=["Operations"],
        summary="Allowlisted source for the Code Explained page",
        response_class=Response,
    )
    async def code(module: str, principal: Identity) -> Response:
        require_reader(principal)
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_FOUND", "That module is not on the allowlist")
        text = (APP_ROOT / relative).read_text(encoding="utf-8")
        return Response(content=text, media_type="text/plain; charset=utf-8")

    return app
