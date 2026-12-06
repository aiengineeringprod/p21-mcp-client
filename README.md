# P21 | MCP Client

A Model Context Protocol client built on the official `mcp` Python SDK. It connects to MCP servers over
**stdio** and **streamable HTTP**, discovers their tools, classifies each one against a deny-by-default
allowlist, and lets a **LangGraph** agent call only the tools policy permits. Tool descriptions and results
are treated as untrusted data.

## Run with Docker Compose (primary path)

```bash
cp .env.example .env
# Replace both replace-* values in .env. Generate each with: openssl rand -hex 32
chmod 600 .env
docker compose up --build -d
curl -s http://127.0.0.1:5221/api/v1/session -H "X-API-Key: $(grep ^P21_API_KEY= .env | cut -d= -f2)"
```

Open **http://127.0.0.1:5221** and paste the `P21_API_KEY` value from `.env`.

| Service | Address | Purpose |
|---|---|---|
| UI (nginx) | http://127.0.0.1:5221 | Tool catalog, live agent run, audit log, knowledge base |
| API (internal) | `api:8000`, proxied at `/api`, `/docs`, `/openapi.json` | Runs, tools, audit, health, metrics |
| Fixture MCP server (internal) | `mcp-fixture:8000/mcp` | Streamable HTTP server used by the agent |
| Traces (Jaeger) | http://127.0.0.1:16721 | OpenTelemetry spans from the API |
| Postgres | internal only | Runs, run events, idempotency keys, audit |

Stop with `docker compose down`. Remove data with `docker compose down -v`.

> The original build ran natively while Docker was unavailable. Current fixture Compose/browser
> evidence is recorded in [verification](docs/verification.md).

## Screenshots

| Tool catalog | Agent run: denied tool |
|---|---|
| ![Tool catalog](docs/screenshots/tool-catalog.png) | ![Agent run](docs/screenshots/agent-run.png) |
| **Agent run: deadline and retry** | **Audit log** |
| ![Timeout](docs/screenshots/agent-run-timeout.png) | ![Audit](docs/screenshots/audit-log.png) |
| **Knowledge base** | **API Explorer** |
| ![About](docs/screenshots/knowledge-about.png) | ![API](docs/screenshots/api-explorer.png) |

Also captured: [Check My Understanding](docs/screenshots/check-my-understanding.png).

## What it does

1. **Discovers tools.** For each in-scope server, `tools/list` is paged. Each tool is classified:
   allowed (on the server's allowlist), denied (not allowlisted), or quarantined (its description contains
   instruction-like text, or its name exceeds the model's 64-character limit).
2. **Runs an agent.** A LangGraph loop plans, calls tools through a gateway, and stops on an answer or the
   step budget. Each run has a wall-clock deadline and can be cancelled.
3. **Gates every call.** The gateway resolves the proposed name, checks policy and the argument schema, then
   invokes with a deadline. Denials are returned to the model as data; the server is never called.
4. **Handles failure honestly.** Only read-only tools (`readOnlyHint=true`) are retried, once by default.
   A side-effecting tool that times out is reported as `unknown_outcome` and is not repeated.
5. **Records everything.** Each run has an ordered trace; policy decisions and tool calls go to a
   tenant-scoped audit table. Idempotency keys make `POST /api/v1/runs` safe to repeat.

## Architecture

```text
 UI (React) ──/api──▶ FastAPI  ──▶ RunManager (one asyncio task per run, deadline, cancel)
                        │              │
                        │              ▼
                        │        LangGraph: plan ─▶ act ─▶ budget ─▶ plan …
                        │                              │
                        │                              ▼
                        │                        ToolGateway ── policy.authorize (deny by default)
                        │                              │
                        │                 ┌────────────┴────────────┐
                        │            stdio transport        streamable HTTP transport
                        │                 │                         │
                        │           fixture (child proc)     fixture (HTTP service)
                        ▼
                 Postgres: runs, run_events, audit_events (tenant-scoped)
```

Detail and the trust-boundary diagram are in [docs/architecture.md](docs/architecture.md). Decisions are in
[docs/ADR](docs/ADR).

## Local run without Docker

Requires Python 3.11+, Node 22+, and a PostgreSQL 16 database (for example, a local cluster on port 5432).

```bash
# Backend
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
export DATABASE_URL=postgresql+asyncpg://p21:<password>@127.0.0.1:5432/p21
export AUTH_KEYS='{"<32+ char key>":{"tenant_id":"learning-lab","caller_id":"local-engineer","role":"steward"}}'
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8221

# Frontend (second terminal)
cd frontend && npm ci && P21_API_URL=http://127.0.0.1:8221 npm run dev    # http://127.0.0.1:5221
```

With no `MCP_SERVERS` set, the API uses one stdio fixture server (`python -m app.mcp.fixture_server`).

## Tests

```bash
# Backend: unit, policy, MCP client-session (stdio and HTTP) and API tests.
# Needs a database whose name starts with p21_test.
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://p21:<password>@127.0.0.1:5432/p21_test pytest -q

# Frontend: type check, unit tests, production build
cd frontend && npx tsc --noEmit && npm test && npm run build

# End-to-end with screenshots (needs the stack running and P21_API_KEY)
cd frontend && P21_API_KEY=<key> P21_BASE_URL=http://127.0.0.1:5221 node node_modules/@playwright/test/cli.js test
```

Requirements, the criterion-to-test mapping and results are in [docs/verification.md](docs/verification.md).

## Security

- **Authentication:** `X-API-Key` maps to tenant, caller and role. Keys must be at least 32 characters.
  Tenant and caller in a request body must match the credential (`IDENTITY_MISMATCH`). The tenant is never
  taken from model output.
- **Roles:** `reader` can discover and read. `operator` and `steward` can start and cancel runs.
- **Deny by default:** a server exposes only the tools in its `allow` list. A tool whose description contains
  instruction-like text is quarantined and cannot be offered or called.
- **Argument checks:** arguments are validated against the tool's input schema before any call. Denials name
  the rule and field, never the value.
- **Untrusted results:** text is stripped of control characters, capped at 2000 characters, scanned for
  instruction-like patterns, and wrapped in an `untrusted_tool_output` frame. The frame cannot be closed early.
  A scan hit is reported and does not grant anything.
- **Secrets:** `.env` is git-ignored and mode 600. `.env.example` has placeholders only. Child processes do not
  inherit configured secrets. Endpoints show a host only, never a query string or credentials.
- **Logging:** validation errors do not echo request values. Metrics use bounded labels only.
- **Threats and residual risk:** see [docs/architecture.md](docs/architecture.md#threat-model).

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `AUTHENTICATION_REQUIRED` | The key in the UI does not match `P21_API_KEY`. Re-read `.env`; keys are not persisted in the browser. |
| `ROLE_REQUIRED` when starting a run | The key has the `reader` role. Use an `operator` or `steward` key. |
| Catalog shows `DEPENDENCY_UNAVAILABLE` for a server | The server is down or its URL is wrong. Check `MCP_SERVERS`. Other servers still appear. |
| A run ends `timed_out` with `RUN_DEADLINE_EXCEEDED` | The run deadline (`deadline_seconds`, up to 60) elapsed. Raise it or shorten the work. |
| `unknown_outcome` on a tool | The side-effecting tool did not answer in time. Check the target system before repeating the request. |
| `RATE_LIMITED` | `MAX_CONCURRENT_RUNS` active runs exist in this process. Wait or cancel one. |
| `IDEMPOTENCY_CONFLICT` | The same `Idempotency-Key` was used with a different body. Use a new key. |
| API unhealthy in Compose | Check `docker compose logs api`. `/health/ready` needs the database; confirm `POSTGRES_PASSWORD` matches. |
| `docker compose` fails with "must be set" | `.env` is missing `P21_API_KEY` or `POSTGRES_PASSWORD`. Copy `.env.example` and fill both. |

## Known limitations and deferred controls

- **Not verified against Azure.** The Azure chat planner and the Bicep template were not run against Azure. Fixture
  mode is the default and was used for all tests.
- **Fixture servers only.** The stdio and HTTP servers are the in-repo fixture. Real tool servers need their own
  allowlists, credentials and review.
- **No OAuth or auth for MCP servers.** HTTP servers are reached without credentials. Production would need
  per-server authentication and secret management.
- **Session per run.** Each run opens its own MCP sessions and closes them. There is no connection pool.
- **Scanner is heuristic.** Pattern matching is evidence for review, not a guarantee. The allowlist is the control.
- **No MCP resources, prompts, sampling, elicitation or subscriptions.** Only `tools/list` and `tools/call`.
- **Single process.** Concurrency is an in-process limit. Runs in flight at a restart are marked `unknown_outcome`.
- **No load test or benchmark.** Latency percentiles are not measured; the PRD's benchmark requirements are deferred.
- **Traces are exported only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.** Jaeger is in Compose, but trace
  queries were not exercised in this verification.

## Project layout

```text
backend/app/         main.py (routes) · runs.py (run manager) · policy.py · untrusted.py · store.py · db.py
backend/app/agent/   graph.py (LangGraph) · gateway.py (tool gate) · planner.py (fixture and Azure models)
backend/app/mcp/     stdio_transport.py · http_transport.py · connection.py · discovery.py · invocation.py
                     registry.py · fixture_server.py (in-repo FastMCP fixture)
backend/tests/       contracts/policy · client sessions · agent graph · API · store
frontend/src/        App.tsx (shell) · Knowledge.tsx · Quiz.tsx · RunTrace.tsx · logic.ts · knowledge-data.ts
frontend/e2e/        Playwright end-to-end spec (also captures screenshots)
api/openapi.json     exported from the running API
deploy/              init.sql (generated from app/db.py) · azure/ (Bicep, not validated)
docs/                architecture.md · verification.md · ADR/ · screenshots/
```

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p21 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
