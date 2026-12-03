"""Process configuration. Secrets come from the environment, never from source."""

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import TypeAdapter

from .contracts import Principal
from .mcp.registry import ServerConfig

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def default_servers() -> list[ServerConfig]:
    """Fixture servers used when MCP_SERVERS is not set (local development and tests)."""
    return [
        ServerConfig(
            name="fixture-stdio",
            transport="stdio",
            command=sys.executable,
            args=["-m", "app.mcp.fixture_server"],
            cwd=str(BACKEND_ROOT),
            allow=["lookup_policy", "word_count", "slow_lookup", "search_notes", "create_ticket"],
        ),
    ]


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_keys: dict[str, Principal]
    servers: list[ServerConfig] = field(default_factory=default_servers)
    provider: str = "fixture"
    azure_endpoint: str = ""
    azure_chat_deployment: str = ""
    azure_api_version: str = "2024-10-21"
    azure_api_key: str = field(default="", repr=False)
    max_concurrent_runs: int = 4
    tool_timeout_seconds: float = 2.0
    tool_max_retries: int = 1

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        provider = os.getenv("MODEL_PROVIDER", "fixture")
        if provider not in {"fixture", "azure"}:
            raise ValueError("MODEL_PROVIDER must be fixture or azure")
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "")
        deployment = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "")
        if provider == "azure" and not (endpoint and deployment):
            raise ValueError("Azure provider requires endpoint and chat deployment")
        servers_json = os.getenv("MCP_SERVERS", "")
        servers = TypeAdapter(list[ServerConfig]).validate_json(servers_json) if servers_json else default_servers()
        names = [server.name for server in servers]
        if len(set(names)) != len(names):
            raise ValueError("MCP server names must be unique")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            servers=servers,
            provider=provider,
            azure_endpoint=endpoint,
            azure_chat_deployment=deployment,
            azure_api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
            tool_timeout_seconds=float(os.getenv("TOOL_TIMEOUT_SECONDS", "2")),
            tool_max_retries=int(os.getenv("TOOL_MAX_RETRIES", "1")),
            max_concurrent_runs=int(os.getenv("MAX_CONCURRENT_RUNS", "4")),
        )
