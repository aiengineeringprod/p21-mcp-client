# Verification

## Current fixture container release (2026-12-06)

[Source-matched report](../../../quality/ci-checks/p21-browser-release/results.json):
**78 backend / 15 frontend / 1 browser test passed, zero skipped**.
Compose configuration, runtime/test image builds, readiness, OpenAPI/Swagger,
browser scenarios and cleanup passed. Seven fresh README-linked screenshots
are persisted in `docs/screenshots/`.

The browser exercises real fixture MCP discovery over stdio and Streamable HTTP,
quarantined metadata, an allowed cited answer, policy denial, bounded slow-read
retry, audit and seven-answer quiz grading. A component regression covers the
repaired Knowledge Base icon mapping.

Repeat from this project:

```bash
python3 .github/scripts/compose_ci.py --project-id p21 --browser
```

This is an isolated working-tree fixture run, not hosted Actions, clean-checkout
reproduction, live Azure or third-party MCP interoperability verification.
Existing databases were untouched; the temporary stack and volumes were removed.

## Historical native verification

## Environment for this verification

| Item | Value |
|---|---|
| Host | macOS (Darwin 27.2), zsh |
| Python | 3.14.7 in a virtualenv outside the project; `mcp` 1.30.0, LangGraph 1.2.25, langchain-core 1.8.5, FastAPI 0.165.0 |
| Node | 26.10.0; frontend dependencies from `package-lock.json` (`npm ci`) |
| PostgreSQL | Native PostgreSQL 18 (Homebrew) on `127.0.0.1:55445`, databases `p21` and `p21_test`. Not the pgvector or `postgres:16` image. |
| Docker | `timeout 15 docker info` exited 1 with no engine response. Docker was not restarted. **Compose was not run** (`docker compose config` and `up` were not executed). |
| Vitest | Run from a colon-free mirror copy in the session scratchpad. The project path contains `:`, which breaks Vitest's jsdom suites. |

## Commands and results

| Check | Command | Result |
|---|---|---|
| Backend tests | `pytest -q` in `backend/` with `TEST_DATABASE_URL` set to `p21_test` | **78 passed, 0 failed** |
| Backend tests by file | per-file runs | contracts and policy 29 · client sessions 10 · agent graph 9 · API 27 · store 3 |
| API flakiness | `test_api.py` run repeatedly | One intermittent failure before the fix: a deadline that expired during server discovery was recorded as `failed` instead of `timed_out`. The run manager now checks the deadline directly. After the fix, 5 consecutive runs passed. |
| Backend lint | `ruff check app tests` | All checks passed |
| Frontend types | `tsc --noEmit` (in place) | Passed |
| Frontend unit tests | `vitest run` (colon-free mirror) | **14 passed, 0 failed** (2 files: quiz 3, logic 11) |
| Frontend build | `npm run build` (in place) | Passed. Output is about 270 kB JavaScript (85 kB gzipped). |
| OpenAPI export | `GET /openapi.json` from the running API | Saved to `api/openapi.json`. 11 paths, 12 operations, all tagged, with summaries. |
| End-to-end and screenshots | Playwright (`node node_modules/@playwright/test/cli.js test`) against the built UI on `127.0.0.1:5221` and the API on `127.0.0.1:8221` | **1 passed.** 7 screenshots written to `docs/screenshots/`. |

Live stack: the UI was served by `vite preview` from the built bundle, proxying `/api` to uvicorn. The API ran with the
fixture stdio server and a separate fixture streamable HTTP server on `127.0.0.1:18321`. This stands in for the
Compose layout, which was not run.

## Acceptance criteria (PRD section 12)

| Criterion | Evidence | Status |
|---|---|---|
| Setup and execution work from a clean checkout using documented commands | README commands for native backend, frontend and tests were executed. The Compose path was **not** executed. | **Partial.** Native: verified. Compose: not verified. |
| API contracts and configuration are versioned | `API_VERSION = "v1"` in routes; `POLICY_VERSION = "p21-policy-v1"` returned by `/api/v1/session` and stored on every run and audit row; `api/openapi.json` exported. Test: `test_operational_endpoints_and_source_allowlist`. | Verified |
| At least 10 positive, negative and boundary test cases | Positive: `test_run_calls_an_allowed_read_only_tool_and_records_the_whole_trace`, `test_stdio_discovery_classifies_every_fixture_tool`, `test_streamable_http_discovery_and_call`. Negative: `test_requests_without_a_key_are_rejected`, `test_reader_can_discover_tools_but_cannot_start_a_run`, `test_denied_tool_is_never_invoked_and_the_denial_is_in_the_trace`, `test_quarantined_tool_is_denied_...`, `test_arguments_failing_the_schema_are_rejected_before_invocation`. Boundary: `test_run_request_accepts_goal_at_exact_maximum`, `test_run_request_rejects_goal_outside_length_bounds[ab]`, `test_run_request_bounds_max_steps[0]` and `[9]`, `test_deadline_is_bounded_at_sixty_seconds`, `test_sanitize_boundary_at_exact_limit_is_not_truncated`. | Verified (over 30 cases) |
| Authorization and tenant isolation tests pass | `test_another_tenant_cannot_read_or_cancel_a_run`, `test_audit_events_are_tenant_scoped_and_record_policy_denials`, `test_body_tenant_that_differs_from_the_credential_is_refused`, `test_unknown_key_is_rejected_...`, `test_the_same_key_in_another_tenant_is_a_separate_run` | Verified |
| Timeout, retry and unknown-outcome behaviour is demonstrated | Read-only timeout retried once then `timeout`: `test_slow_read_only_tool_past_deadline_is_retried_once_then_timed_out`, and in `test_mcp_client_sessions.py`. Side-effecting timeout as `unknown_outcome` with no retry: `test_side_effecting_tool_past_deadline_reports_unknown_outcome_without_retry`. Run deadline as `timed_out`: `test_run_deadline_is_enforced_as_timed_out`. Restart recovery as `unknown_outcome`: `test_runs_left_in_flight_are_marked_unknown_outcome_on_restart`. | Verified |
| Traces and operational metrics are queryable | Run trace via `GET /api/v1/runs/{id}` (`test_run_calls_an_allowed...`); audit via `GET /api/v1/audit` (`test_audit_events_are_tenant_scoped...`); `/metrics` (`test_operational_endpoints_...`). OpenTelemetry spans are emitted, but the test suite does not assert on exported spans, and Jaeger was not run. | Partial. Spans not verified end to end. |
| README includes architecture, local run, test, security and troubleshooting | `README.md`, `docs/architecture.md` (including threat model) | Verified by inspection |
| Known limitations and deferred production controls are documented | README "Known limitations", `docs/architecture.md` threat model, ADRs 0001 and 0002 | Verified by inspection |

## Functional requirements (PRD section 5)

| Requirement | Where it is covered |
|---|---|
| 1. Validated request with tenant, caller, purpose, correlation | `RunRequest` contract; identity checks; `X-Request-ID` header; purpose stored and audited. Tests: `test_run_request_*`, `test_body_tenant_that_differs_...`. |
| 2. Execution through explicit, versioned contracts | Pydantic models in `contracts.py`; OpenAPI export. |
| 3. Validate model-generated and external proposals | `authorize` checks allowlist, quarantine and argument schema. Tests: `test_policy_denial_is_returned_to_the_model_without_calling_the_server`, `test_unknown_tool_name_is_reported_as_not_found`, `test_arguments_failing_the_schema...`. |
| 4. Deadlines, budgets, retry limits, cancellation | `asyncio.timeout` for runs and calls; `max_steps`; bounded retry; `POST /runs/{id}/cancel`. Tests: `test_cancel_stops_an_active_run_and_records_cancelled`, `test_step_budget_stops_the_run_with_budget_exhausted`. |
| 5. Durable state for idempotency, recovery and audit | Postgres tables; `test_replayed_idempotency_key_...`, `test_reusing_an_idempotency_key_with_a_different_body_conflicts`, `test_same_key_and_same_body_return_...`. |
| 6. Structured result, evidence references, actionable error codes | `RunDetail` with events; error envelope `{error:{code,message},request_id}`. |
| 7. Health, readiness and metrics | `/health/live`, `/health/ready`, `/metrics`. |
| 8. Deterministic fixtures and replayable scenarios | In-repo FastMCP fixture; `FixturePlanner`; scenario buttons in the UI. |

## Frontend requirements

- Knowledge Base menu in the order required: About this Project, Code Explained, Tools & Frameworks, Term Glossary, API Explorer.
- Check My Understanding at the bottom of the left menu: 4 tracks with 7 questions each. Tested by `Quiz.test.tsx`.
- Inline SVG infographics for the MCP handshake, agent loop, trust boundary and retry rule. Animations are disabled under `prefers-reduced-motion` by the shared stylesheet.
- Live run: the UI polls the persisted run until it reaches a terminal state. The trace is built by `traceLines` (`logic.test.ts`).

## Not verified

- **Docker Compose:** not run. `docker compose config --quiet` and `docker compose up --build -d` were not executed, and so `/health/ready` through Compose was not checked. The Compose file and Dockerfiles were written but not built.
- **Azure:** live Azure OpenAI was not called. The `AzurePlanner` is untested in this run; the fixture planner was used throughout. `deploy/azure/main.bicep` was not compiled with `az bicep build` and not deployed (no Azure CLI or access).
- **Jaeger and OTLP export:** spans are created, but the OTLP exporter and Jaeger UI were not exercised.
- **Load and latency:** no p50, p95 or p99 measurements, no throughput under a declared workload, and no load test. The PRD's benchmark requirement is deferred.
- **Real MCP servers:** only the in-repo fixture was used. Third-party servers, OAuth-protected servers and the MCP inspector were not tested.
- **Frontend Docker targets:** the `ui-tests` and `tests` Dockerfile targets were not built.
- **Database password authentication:** the native test cluster accepted connections whose password differed from the one it was initialised with, so it does not exercise password authentication. Compose sets `POSTGRES_PASSWORD` but was not run.
- **Browsers:** Playwright ran only in Chromium on macOS.
