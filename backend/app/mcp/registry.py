"""Configured MCP servers. Deny by default: a server exposes only the tools named in its allowlist."""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    transport: Literal["stdio", "streamable_http"]
    command: str | None = Field(default=None, max_length=256, description="stdio only: executable")
    args: list[str] = Field(default_factory=list, max_length=16, description="stdio only: arguments")
    cwd: str | None = Field(default=None, max_length=512, description="stdio only: working directory")
    url: str | None = Field(default=None, max_length=512, description="streamable_http only: endpoint URL")
    allow: list[str] = Field(default_factory=list, max_length=64, description="Tool names this server may expose")

    @model_validator(mode="after")
    def transport_fields(self) -> "ServerConfig":
        if self.transport == "stdio" and not self.command:
            raise ValueError("stdio servers need a command")
        if self.transport == "streamable_http":
            if not self.url or urlsplit(self.url).scheme not in {"http", "https"}:
                raise ValueError("streamable_http servers need an http(s) url")
        return self

    def endpoint(self) -> str:
        """Display form. Never includes query strings, credentials or arguments."""
        if self.transport == "stdio":
            return (self.command or "").rsplit("/", 1)[-1]
        parts = urlsplit(self.url or "")
        return f"{parts.scheme}://{parts.hostname}{f':{parts.port}' if parts.port else ''}"
