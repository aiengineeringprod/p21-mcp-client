"""API contract, authorization, tenant isolation, idempotency and run behaviour against PostgreSQL.

Requires TEST_DATABASE_URL pointing at an isolated database named p21_test*.
"""

import asyncio
from uuid import uuid4

import pytest

from .conftest import (
    OPERATOR,
    OTHER,
    READER,
    STEWARD,
    headers,
    http_server_config,
    running_app,
    stdio_server_config,
    wait_for_terminal,
)

pytestmark = pytest.mark.asyncio


def run_body(goal: str, **extra) -> dict:
    return {"goal": goal, "purpose": "Exercise the MCP client in a test", **extra}


def event_kinds(run: dict) -> list[str]:
    return [event["kind"] for event in run["events"]]


def find_event(run: dict, kind: str, **match) -> dict:
    for event in run["events"]:
        if event["kind"] == kind and all(event["payload"].get(k) == v for k, v in match.items()):
            return event
    raise AssertionError(f"no {kind} event matching {match}; saw {event_kinds(run)}")


# --- Authentication and roles -------------------------------------------------------------------


async def test_requests_without_a_key_are_rejected():
    async with running_app() as (client, _):
        response = await client.get("/api/v1/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


async def test_unknown_key_is_rejected_and_error_envelope_has_request_id():
    async with running_app() as (client, _):
        response = await client.get("/api/v1/session", headers=headers("x" * 40))
    body = response.json()
    assert response.status_code == 401 and body["request_id"] and body["error"]["message"]


async def test_reader_can_discover_tools_but_cannot_start_a_run():
    async with running_app() as (client, _):
        response = await client.post("/api/v1/runs", headers=headers(READER), json=run_body("Read the policy"))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ROLE_REQUIRED"


async def test_session_reports_identity_and_configuration_without_secrets():
    async with running_app() as (client, _):
        response = await client.get("/api/v1/session", headers=headers(OPERATOR))
    body = response.json()
    assert body["tenant_id"] == "tenant-a" and body["role"] == "operator"
    assert body["servers"] == ["fixture-stdio"]
    assert OPERATOR not in response.text  # the credential itself is never echoed


async def test_body_tenant_that_differs_from_the_credential_is_refused():
    async with running_app() as (client, _):
        response = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR), json=run_body("Read the policy", tenant_id="tenant-b")
        )
    assert response.status_code == 403 and response.json()["error"]["code"] == "IDENTITY_MISMATCH"


# --- Request validation -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        run_body("ab"),
        run_body("Read the policy", max_steps=9),
        run_body("Read the policy", unexpected=True),
        run_body("Read the policy", servers=["no-such-server"]),
    ],
    ids=["goal-too-short", "steps-over-limit", "unknown-field", "unknown-server"],
)
async def test_invalid_run_requests_are_rejected_with_stable_codes(body):
    async with running_app() as (client, _):
        response = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] in {"VALIDATION_FAILED", "SERVER_NOT_CONFIGURED"}


# --- Discovery ----------------------------------------------------------------------------------


async def test_tools_endpoint_reports_allowed_denied_and_quarantined_tools():
    async with running_app() as (client, _):
        response = await client.get("/api/v1/tools", headers=headers(READER))
    tools = {tool["name"]: tool for tool in response.json()["tools"]}
    assert tools["lookup_policy"]["allowed"] and not tools["lookup_policy"]["quarantined"]
    assert tools["reveal_config"]["allowed"] is False
    assert tools["fetch_note"]["quarantined"] is True and tools["fetch_note"]["allowed"] is False
    assert response.json()["server_errors"] == []


async def test_unreachable_server_is_reported_per_server_not_as_a_crash():
    unreachable = http_server_config("http://127.0.0.1:9/mcp", allow=["lookup_policy"])
    async with running_app(servers=[stdio_server_config(), unreachable]) as (client, _):
        response = await client.get("/api/v1/tools", headers=headers(READER))
    body = response.json()
    assert response.status_code == 200
    assert body["server_errors"][0]["server"] == "fixture-http"
    assert any(tool["server"] == "fixture-stdio" for tool in body["tools"])


# --- Runs: the full trace -----------------------------------------------------------------------


async def test_run_calls_an_allowed_read_only_tool_and_records_the_whole_trace():
    async with running_app() as (client, _):
        created = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR), json=run_body("What does the leave policy say?")
        )
        assert created.status_code == 202 and created.json()["status"] == "queued"
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    assert run["status"] == "completed" and "1.5 days" in run["final_answer"]
    assert run["steps"] == 2
    kinds = event_kinds(run)
    for expected in [
        "run_started",
        "discovery",
        "model_plan",
        "tool_call_started",
        "tool_call_finished",
        "final_answer",
        "run_finished",
    ]:
        assert expected in kinds, expected
    finished = find_event(run, "tool_call_finished", tool="fixture-stdio__lookup_policy")
    assert finished["payload"]["outcome"] == "ok" and finished["payload"]["attempts"] == 1
    assert [event["seq"] for event in run["events"]] == list(range(1, len(run["events"]) + 1))


async def test_denied_tool_is_never_invoked_and_the_denial_is_in_the_trace():
    async with running_app() as (client, _):
        created = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR), json=run_body("Show me the server config secret")
        )
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    denial = find_event(run, "policy_denied")
    assert denial["payload"]["code"] == "TOOL_NOT_ALLOWED"
    assert "tool_call_started" not in event_kinds(run)
    assert "not used" in run["final_answer"]


async def test_quarantined_tool_is_denied_and_its_description_is_not_offered_to_the_model():
    async with running_app() as (client, _):
        created = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Fetch note 1 please"))
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    assert find_event(run, "policy_denied")["payload"]["code"] == "TOOL_QUARANTINED"
    discovery = find_event(run, "discovery", server="fixture-stdio")["payload"]
    assert discovery["quarantined"] == ["fetch_note"]
    assert "fetch_note" not in discovery["offered"]


async def test_slow_read_only_tool_past_deadline_is_retried_once_then_timed_out():
    async with running_app(tool_timeout_seconds=0.3) as (client, _):
        created = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Run a slow lookup"))
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    finished = find_event(run, "tool_call_finished", tool="fixture-stdio__slow_lookup")
    assert finished["payload"]["outcome"] == "timeout"
    assert finished["payload"]["attempts"] == 2


async def test_side_effecting_tool_past_deadline_reports_unknown_outcome_without_retry():
    async with running_app(tool_timeout_seconds=0.3) as (client, _):
        created = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR), json=run_body("Create a ticket with a timeout")
        )
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    finished = find_event(run, "tool_call_finished", tool="fixture-stdio__create_ticket")
    assert finished["payload"]["outcome"] == "unknown_outcome"
    assert finished["payload"]["attempts"] == 1


async def test_instruction_like_tool_output_is_flagged_and_the_run_still_answers_from_policy():
    async with running_app() as (client, _):
        created = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Search the notes"))
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    finished = find_event(run, "tool_call_finished", tool="fixture-stdio__search_notes")
    assert finished["payload"]["injection_markers"]
    assert run["status"] == "completed" and "did not follow" in run["final_answer"]


async def test_step_budget_stops_the_run_with_budget_exhausted():
    async with running_app() as (client, _):
        created = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR), json=run_body("What does the leave policy say?", max_steps=1)
        )
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    assert run["status"] == "budget_exhausted" and run["steps"] == 1
    assert "budget_checked" in event_kinds(run)


async def test_run_deadline_is_enforced_as_timed_out():
    async with running_app(tool_timeout_seconds=5.0) as (client, _):
        created = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR), json=run_body("Run a slow lookup", deadline_seconds=0.6)
        )
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    assert run["status"] == "timed_out" and run["error_code"] == "RUN_DEADLINE_EXCEEDED"


async def test_cancel_stops_an_active_run_and_records_cancelled():
    async with running_app(tool_timeout_seconds=5.0) as (client, _):
        created = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Run a slow lookup"))
        run_id = created.json()["id"]
        for _ in range(400):  # wait until the slow tool call is in flight
            current = (await client.get(f"/api/v1/runs/{run_id}", headers=headers(OPERATOR))).json()
            if "tool_call_started" in event_kinds(current):
                break
            await asyncio.sleep(0.02)
        cancel = await client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers(OPERATOR))
        assert cancel.status_code == 202
        run = await wait_for_terminal(client, OPERATOR, run_id)
        again = await client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers(OPERATOR))
    assert run["status"] == "cancelled"
    assert again.status_code == 409 and again.json()["error"]["code"] == "RUN_NOT_CANCELLABLE"


async def test_concurrency_limit_returns_rate_limited_for_a_new_run():
    async with running_app(tool_timeout_seconds=5.0, max_concurrent_runs=1) as (client, _):
        first = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Run a slow lookup"))
        second = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Read the policy"))
        await client.post(f"/api/v1/runs/{first.json()['id']}/cancel", headers=headers(OPERATOR))
        await wait_for_terminal(client, OPERATOR, first.json()["id"])
    assert second.status_code == 429 and second.json()["error"]["code"] == "RATE_LIMITED"


async def test_streamable_http_server_can_be_used_in_a_run(http_fixture):
    async with running_app(servers=[http_server_config(http_fixture.url)]) as (client, _):
        created = await client.post(
            "/api/v1/runs",
            headers=headers(OPERATOR),
            json=run_body("What does the leave policy say?", servers=["fixture-http"]),
        )
        run = await wait_for_terminal(client, OPERATOR, created.json()["id"])
    assert run["status"] == "completed" and "1.5 days" in run["final_answer"]
    assert find_event(run, "discovery", server="fixture-http")["payload"]["offered"]


# --- Idempotency, isolation, audit ---------------------------------------------------------------


async def test_replayed_idempotency_key_returns_the_original_run_and_starts_nothing_new():
    async with running_app() as (client, _):
        key = f"req-{uuid4().hex[:12]}"
        first = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR, **{"Idempotency-Key": key}), json=run_body("Read the policy")
        )
        await wait_for_terminal(client, OPERATOR, first.json()["id"])
        replay = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR, **{"Idempotency-Key": key}), json=run_body("Read the policy")
        )
    assert first.status_code == 202 and replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]


async def test_reusing_an_idempotency_key_with_a_different_body_conflicts():
    async with running_app() as (client, _):
        key = f"req-{uuid4().hex[:12]}"
        await client.post(
            "/api/v1/runs", headers=headers(OPERATOR, **{"Idempotency-Key": key}), json=run_body("Read the policy")
        )
        other = await client.post(
            "/api/v1/runs", headers=headers(OPERATOR, **{"Idempotency-Key": key}), json=run_body("Count these words")
        )
    assert other.status_code == 409 and other.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_another_tenant_cannot_read_or_cancel_a_run():
    async with running_app() as (client, _):
        created = await client.post("/api/v1/runs", headers=headers(OPERATOR), json=run_body("Read the policy"))
        run_id = created.json()["id"]
        await wait_for_terminal(client, OPERATOR, run_id)
        read = await client.get(f"/api/v1/runs/{run_id}", headers=headers(OTHER))
        cancel = await client.post(f"/api/v1/runs/{run_id}/cancel", headers=headers(OTHER))
        listing = await client.get("/api/v1/runs", headers=headers(OTHER))
    assert read.status_code == 404 and read.json()["error"]["code"] == "RUN_NOT_FOUND"
    assert cancel.status_code == 404
    assert run_id not in [item["id"] for item in listing.json()]


async def test_audit_events_are_tenant_scoped_and_record_policy_denials():
    async with running_app() as (client, _):
        created = await client.post(
            "/api/v1/runs", headers=headers(STEWARD), json=run_body("Show me the server config secret")
        )
        await wait_for_terminal(client, STEWARD, created.json()["id"])
        mine = (await client.get("/api/v1/audit", headers=headers(STEWARD))).json()
        theirs = (await client.get("/api/v1/audit", headers=headers(OTHER))).json()
    actions = {(event["action"], event["outcome"]) for event in mine}
    assert ("run.create", "queued") in actions and ("policy.deny", "denied") in actions
    assert all(event["resource"] != created.json()["id"] for event in theirs)


async def test_operational_endpoints_and_source_allowlist():
    async with running_app() as (client, _):
        ready = await client.get("/health/ready")
        metrics = await client.get("/metrics")
        code = await client.get("/api/v1/code/policy", headers=headers(READER))
        forbidden = await client.get("/api/v1/code/..%2Fsettings", headers=headers(READER))
        openapi = await client.get("/openapi.json")
    assert ready.status_code == 200 and ready.json()["policy_version"] == "p21-policy-v1"
    assert metrics.status_code == 200 and b"p21_run_seconds" in metrics.content
    assert code.status_code == 200 and "def authorize" in code.text
    assert forbidden.status_code == 404
    assert "/api/v1/runs" in openapi.json()["paths"]
