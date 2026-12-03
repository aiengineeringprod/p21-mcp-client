# ADR 0001: Use the official MCP SDK (1.x) with stdio and streamable HTTP transports

## Status
Accepted for this project.

## Context
The PRD requires an MCP client built on the official Python SDK that connects over stdio and streamable HTTP
and discovers and calls tools. The SDK line in use changed its API at 2.0 (for example, FastMCP was renamed to
MCPServer, and the HTTP client helper was renamed). The 1.x line is the documented, widely used API.

## Decision
- Depend on `mcp>=1.23,<2`. The transport helpers and `FastMCP` used here are the 1.x API.
- One module per transport: `stdio_transport.py` and `http_transport.py`. `connection.py` selects between them,
  so callers never branch on transport.
- The fixture server is built with `FastMCP`. It runs over stdio for the in-process client tests and over
  streamable HTTP as a Compose service.
- The SDK's `streamable_http_client` takes an explicit `httpx.AsyncClient`, which lets us set a long read timeout
  for SSE streams.

## Consequences
- Upgrading to 2.x is a deliberate migration, not a version bump.
- The fixture disables DNS-rebinding protection on its HTTP endpoint so the Compose service name is accepted.
  This is acceptable only because the port is internal and unpublished. It is documented in `fixture_server.py`.
- Tests exercise the real SDK over real processes and sockets, so the client-session tests cover the SDK's behaviour,
  not a mock of it.
