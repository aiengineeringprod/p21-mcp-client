# Architecture

## Components

| Component | File | Responsibility |
|---|---|---|
| API | `backend/app/main.py` | Authentication, roles, identity checks, routes, error envelope, health, metrics, OpenAPI |
| Config | `backend/app/config.py` | Environment settings, `MCP_SERVERS` parsing, fixture defaults |
| Server registry | `backend/app/mcp/registry.py` | `ServerConfig`: transport, endpoint display, allowlist |
| Transports | `backend/app/mcp/stdio_transport.py`, `http_transport.py` | One session per transport, both initialised with `session.initialize()` |
| Connection | `backend/app/mcp/connection.py` | Selects the transport for a configured server |
| Discovery | `backend/app/mcp/discovery.py` | Pages through `tools/list`; hands each tool to policy |
| Policy | `backend/app/policy.py` | `ToolRecord`, classification (allowlist, quarantine, name length), `authorize` (argument schema) |
| Invocation | `backend/app/mcp/invocation.py` | `tools/call` with a deadline, bounded retry for read-only tools, unknown-outcome rule |
| Untrusted content | `backend/app/untrusted.py` | Sanitize, cap, scan, frame |
| Gateway | `backend/app/agent/gateway.py` | The only path from a model proposal to a server; emits trace and audit events |
| Planner | `backend/app/agent/planner.py` | `FixturePlanner` (deterministic) and `AzurePlanner` (function tools) |
| Graph | `backend/app/agent/graph.py` | LangGraph: `plan → act → budget → plan`, stops on an answer |
| Run manager | `backend/app/runs.py` | One task per run; deadline; cancel; sessions opened and closed in the task |
| Store | `backend/app/store.py`, `db.py` | Runs, ordered run events, idempotency keys, tenant-scoped audit |
| Fixture server | `backend/app/mcp/fixture_server.py` | In-repo `FastMCP` server for stdio and streamable HTTP |

## Run lifecycle

```text
POST /api/v1/runs  (Idempotency-Key)
  ├─ identity + role checks, servers validated
  ├─ store.create_run  (replay → 200 original run; key+other body → 409)
  ├─ audit run.create
  └─ 202 queued ──▶ background task
                      running
                      ├─ open each in-scope server (failures recorded as server_unavailable)
                      ├─ discovery events (offered / denied / quarantined per server)
                      ├─ graph:
                      │    plan    → model_plan(proposed names)
                      │    act     → gateway.execute per proposed call:
                      │                 policy_denied | tool_call_started → tool_call_finished
                      │    budget  → budget_checked (when steps are spent)
                      ├─ final_answer
                      └─ finally: status, run_finished, audit run.finish, metrics
                      Status: completed | budget_exhausted | timed_out | cancelled | failed
                      (in-flight at restart → unknown_outcome)
```

## Timing and retries

| Limit | Default | Enforced by |
|---|---|---|
| Run deadline | 20 s (request, max 60) | `asyncio.timeout` around the whole run → `timed_out` |
| Tool call deadline | `TOOL_TIMEOUT_SECONDS` = 2 | `asyncio.timeout` around `call_tool` |
| Tool retries | `TOOL_MAX_RETRIES` = 1, read-only only | `invoke_tool` |
| Model turns | `max_steps` = 4 (max 8) | LangGraph `budget` node |
| Concurrent runs | `MAX_CONCURRENT_RUNS` = 4 | `RunManager.submit` → `429 RATE_LIMITED` |

Outcomes of a tool call: `ok`, `tool_error` (the tool reported `isError`), `timeout` and `transport_error`
(read-only, after retries), and `unknown_outcome` (side-effecting; never retried).

## Threat model

Scope: the client process, its MCP sessions and the API that starts runs.

| Threat (STRIDE) | Example | Control | Residual risk |
|---|---|---|---|
| Spoofing | A caller claims another tenant | Tenant and caller come from the API key; body values must match | A leaked key grants that tenant's access |
| Tampering | A tool description injects instructions | Quarantine; argument schema; allowlist | Heuristic scan can miss paraphrases |
| Tampering | A tool result injects instructions | Sanitize, cap, frame; scan flags; policy unchanged | The model may still be swayed in wording |
| Repudiation | A denied call is disputed | Audit events with action, resource, outcome, policy version | Audit has no signature or external sink yet |
| Information disclosure | A result or argument leaks personal data | Values not echoed in denials; trace stores argument keys, result sizes and a 2000-char cap | Result text is stored in the run's final answer when the model repeats it |
| Information disclosure | Cross-tenant read | Every query filters by tenant; 404 for other tenants | Single database, no row-level security |
| Denial of service | Many concurrent runs or slow tools | Concurrency cap; deadlines; per-call timeouts | No per-tenant quota |
| Denial of service | A server returns endless pages | Pagination limit of 20 pages | Large single pages are not limited |
| Elevation of privilege | Model calls `reveal_config` | Not allowlisted → `TOOL_NOT_ALLOWED`, server never called | Allowlists are configuration; a mistake widens access |
| Elevation of privilege | A side-effecting call is retried and duplicated | Retries only for read-only tools; `unknown_outcome` otherwise | Verification is manual |

Egress: the client connects only to configured servers. HTTP endpoints are displayed as host and port only.

## Observability

- **Run trace:** `GET /api/v1/runs/{id}` returns the ordered events. Sequence numbers are gap-free per run.
- **Audit:** `GET /api/v1/audit` returns the tenant's most recent policy decisions, runs and tool calls.
- **Metrics:** `/metrics` exposes `p21_runs`, `p21_tool_calls`, `p21_policy_decisions` and `p21_run_seconds`.
  Labels are bounded enums. There are no tenant or content labels.
- **Traces:** spans `p21.run`, `p21.model_plan`, `p21.policy_check` and `p21.tool_call` are exported to an OTLP
  endpoint when `OTEL_EXPORTER_OTLP_ENDPOINT` is set. Compose includes Jaeger for this.

## Data

- `runs_v1`: one row per run; unique `(tenant_id, idempotency_key)`; request hash for replay checks.
- `run_events_v1`: ordered events per run; unique `(run_id, seq)`; payload is JSON with bounded fields.
- `audit_events_v1`: tenant-scoped audit rows with policy version and detail.

The schema is created at startup by `db.py` (idempotent `CREATE ... IF NOT EXISTS`). `deploy/init.sql` is generated
from the same statements.

## Decisions

See [ADR 0001](ADR/0001-official-sdk-and-two-transports.md) and
[ADR 0002](ADR/0002-deny-by-default-and-untrusted-tool-content.md).
