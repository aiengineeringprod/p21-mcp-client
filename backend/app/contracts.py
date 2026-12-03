"""Versioned API contracts, the principal model and the error envelope.

Every model here is strict: unknown fields are rejected so a typo cannot silently change behaviour.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

API_VERSION = "v1"
POLICY_VERSION = "p21-policy-v1"
RUN_STATUSES = (
    "queued",
    "running",
    "completed",
    "budget_exhausted",
    "timed_out",
    "cancelled",
    "failed",
    "unknown_outcome",
)
TERMINAL_STATUSES = frozenset(RUN_STATUSES) - {"queued", "running"}
RUN_ROLES = frozenset({"operator", "steward"})
READ_ROLES = frozenset({"reader", "operator", "steward"})


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    caller_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    role: Literal["reader", "operator", "steward"]


class DomainError(Exception):
    """An expected failure with a stable code. Rendered as the standard error envelope."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class RunRequest(BaseModel):
    """Body for starting an agent run. Tenant and caller, when sent, must match the credential."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "goal": "What does the leave policy say about carry-over?",
                    "purpose": "Answer an employee question with a cited policy",
                    "servers": [],
                    "max_steps": 3,
                    "deadline_seconds": 20,
                }
            ]
        },
    )

    goal: str = Field(min_length=3, max_length=500, description="Natural-language task for the agent.")
    purpose: str = Field(min_length=3, max_length=200, description="Why the run is needed, for audit.")
    tenant_id: str | None = Field(default=None, max_length=80)
    caller_id: str | None = Field(default=None, max_length=80)
    servers: list[str] = Field(
        default_factory=list, max_length=8, description="MCP servers in scope. Empty means all configured."
    )
    max_steps: int = Field(default=4, ge=1, le=8, description="Maximum model turns, including tool turns.")
    deadline_seconds: float = Field(default=20.0, gt=0, le=60, description="Wall-clock deadline for the run.")

    @field_validator("goal", "purpose")
    @classmethod
    def no_control_characters(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\t\n" for char in value):
            raise ValueError("control characters are not allowed")
        return value


class ToolView(BaseModel):
    server: str
    name: str
    title: str | None
    description: str = Field(description="Sanitized and truncated. Treated as untrusted text.")
    read_only: bool
    allowed: bool
    quarantined: bool
    reasons: list[str]
    input_schema: dict[str, Any]


class ServerView(BaseModel):
    name: str
    transport: Literal["stdio", "streamable_http"]
    endpoint: str = Field(description="Command name or URL host only. Credentials are never shown.")
    allowed_tools: list[str]


class ServerError(BaseModel):
    server: str
    code: str
    message: str


class ToolCatalog(BaseModel):
    policy_version: str
    tools: list[ToolView]
    server_errors: list[ServerError]


class EventView(BaseModel):
    seq: int
    kind: str
    payload: dict[str, Any]
    created_at: datetime


class RunView(BaseModel):
    id: str
    tenant_id: str
    caller_id: str
    purpose: str
    goal: str
    status: str
    servers: list[str]
    steps: int
    max_steps: int
    final_answer: str
    error_code: str | None
    policy_version: str
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class RunDetail(RunView):
    events: list[EventView]


class AuditEventView(BaseModel):
    id: int
    action: str
    resource: str
    outcome: str
    policy_version: str
    detail: dict[str, Any]
    created_at: datetime


class SessionView(BaseModel):
    tenant_id: str
    caller_id: str
    role: str
    servers: list[str]
    policy_version: str
    model_provider: str
