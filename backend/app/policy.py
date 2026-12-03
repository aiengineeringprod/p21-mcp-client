"""Tool policy: deny by default, quarantine instruction-like metadata, validate arguments.

Every tool call passes through `authorize` in the gateway before it reaches a server. The model
can propose any tool name; only this function decides. The tenant never comes from model output.
"""

from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from .contracts import POLICY_VERSION
from .mcp.registry import ServerConfig
from .untrusted import injection_markers, sanitize

DESCRIPTION_LIMIT = 400
MAX_QUALIFIED_NAME = 64  # model tool-name limit across providers
__all__ = ["POLICY_VERSION", "Decision", "ToolRecord", "authorize", "evaluate_tool"]


@dataclass(frozen=True)
class ToolRecord:
    server: str
    name: str
    qualified: str
    title: str | None
    description: str
    read_only: bool
    input_schema: dict[str, Any]
    allowed: bool
    quarantined: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def offered(self) -> bool:
        """Only allowed, non-quarantined tools are shown to the model."""
        return self.allowed and not self.quarantined


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str | None = None
    reason: str = ""


def qualified_name(server: str, tool: str) -> str:
    return f"{server}__{tool}"


def evaluate_tool(config: ServerConfig, raw: Any) -> ToolRecord:
    """Classify one tool advertised by a server. Nothing here trusts the server's own labels."""
    name = str(raw.name)
    description, _ = sanitize(raw.description or "", DESCRIPTION_LIMIT)
    annotations = raw.annotations
    read_only = bool(annotations and annotations.readOnlyHint is True)
    schema = raw.inputSchema if isinstance(raw.inputSchema, dict) else {}
    reasons: list[str] = []
    markers = injection_markers(raw.description or "")
    if markers:
        reasons.append("DESCRIPTION_INSTRUCTIONS:" + ",".join(markers))
    qualified = qualified_name(config.name, name)
    if len(qualified) > MAX_QUALIFIED_NAME:
        reasons.append("NAME_TOO_LONG")
    if name not in config.allow:
        reasons.append("NOT_IN_ALLOWLIST")
    allowed = name in config.allow and not reasons
    quarantined = bool(markers) or "NAME_TOO_LONG" in reasons
    return ToolRecord(
        server=config.name,
        name=name,
        qualified=qualified,
        title=raw.title,
        description=description,
        read_only=read_only,
        input_schema=schema,
        allowed=allowed,
        quarantined=quarantined,
        reasons=tuple(reasons),
    )


def authorize(record: ToolRecord, arguments: Any) -> Decision:
    """Final enforcement point. Returns a denial code; never echoes argument values."""
    if record.quarantined:
        return Decision(False, "TOOL_QUARANTINED", "Tool metadata failed the untrusted-content scan")
    if not record.allowed:
        return Decision(False, "TOOL_NOT_ALLOWED", "Tool is not in the server allowlist")
    if not isinstance(arguments, dict):
        return Decision(False, "ARGUMENTS_INVALID", "Arguments must be a JSON object")
    try:
        validator = Draft202012Validator(record.input_schema or {"type": "object"})
    except SchemaError:
        return Decision(False, "TOOL_QUARANTINED", "Tool advertised an invalid input schema")
    errors = sorted(validator.iter_errors(arguments), key=lambda error: list(error.path))
    if errors:
        # Report the rule and the field name only. The offending value may be personal data.
        first = errors[0]
        location = ".".join(str(part) for part in first.path) or "arguments"
        return Decision(False, "ARGUMENTS_INVALID", f"{location}: failed rule {first.validator}")
    return Decision(True)
