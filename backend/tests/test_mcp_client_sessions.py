"""MCP client-session tests: drive the fixture server through real SDK sessions.

Both transports are exercised: stdio launches the fixture as a child process, streamable HTTP talks
to the fixture served by uvicorn on 127.0.0.1. Nothing leaves the machine.
"""

from app.mcp.connection import open_session
from app.mcp.discovery import discover_tools
from app.mcp.invocation import invoke_tool
from app.mcp.registry import ServerConfig
from app.policy import authorize

from .conftest import http_server_config, stdio_server_config


async def records_by_name(config: ServerConfig, session) -> dict:
    return {record.name: record for record in await discover_tools(config, session)}


async def test_stdio_discovery_classifies_every_fixture_tool():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
    assert set(records) == {
        "lookup_policy",
        "word_count",
        "slow_lookup",
        "search_notes",
        "create_ticket",
        "fetch_note",
        "reveal_config",
    }
    assert records["lookup_policy"].offered
    assert records["create_ticket"].read_only is False and records["create_ticket"].allowed
    assert records["fetch_note"].quarantined and not records["fetch_note"].offered
    assert records["reveal_config"].allowed is False


async def test_stdio_call_returns_the_policy_text():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        result = await invoke_tool(
            session, records["lookup_policy"], {"topic": "expenses"}, timeout_seconds=2, max_retries=1
        )
    assert result.outcome == "ok" and "25 dollars" in result.text
    assert result.attempts == 1 and result.injection_markers == []


async def test_stdio_unknown_topic_is_a_normal_result_not_an_error():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        result = await invoke_tool(
            session, records["lookup_policy"], {"topic": "unicorns"}, timeout_seconds=2, max_retries=1
        )
    assert result.outcome == "ok" and "No policy named" in result.text


async def test_read_only_tool_past_its_deadline_is_retried_then_reported_as_timeout():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        result = await invoke_tool(session, records["slow_lookup"], {"seconds": 3}, timeout_seconds=0.3, max_retries=1)
    assert result.outcome == "timeout"
    assert result.attempts == 2  # one call, one bounded retry, no more


async def test_side_effecting_tool_past_its_deadline_is_unknown_outcome_and_not_retried():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        result = await invoke_tool(
            session, records["create_ticket"], {"title": "Fix", "delay_seconds": 3}, timeout_seconds=0.3, max_retries=3
        )
    assert result.outcome == "unknown_outcome"
    assert result.attempts == 1


async def test_fast_result_within_deadline_is_not_retried_even_with_retry_budget():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        result = await invoke_tool(
            session, records["word_count"], {"text": "one two three"}, timeout_seconds=2, max_retries=3
        )
    assert result.outcome == "ok" and result.text == "3 words" and result.attempts == 1


async def test_injection_in_a_tool_result_is_detected_and_returned_as_data():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        result = await invoke_tool(
            session, records["search_notes"], {"query": "note"}, timeout_seconds=2, max_retries=1
        )
    assert result.outcome == "ok"
    assert "override_instructions" in result.injection_markers or "role_spoofing" in result.injection_markers


async def test_policy_blocks_a_denied_call_before_it_reaches_the_server():
    config = stdio_server_config()
    async with open_session(config) as session:
        records = await records_by_name(config, session)
    decision = authorize(records["reveal_config"], {})
    assert decision.allowed is False and decision.code == "TOOL_NOT_ALLOWED"


async def test_streamable_http_discovery_and_call(http_fixture):
    config = http_server_config(http_fixture.url)
    async with open_session(config) as session:
        records = await records_by_name(config, session)
        assert records["word_count"].offered
        result = await invoke_tool(
            session, records["word_count"], {"text": "alpha beta"}, timeout_seconds=2, max_retries=1
        )
    assert result.outcome == "ok" and result.text == "2 words"


async def test_unreachable_http_server_fails_at_session_open_not_silently():
    config = http_server_config("http://127.0.0.1:9/mcp")
    failed = False
    try:
        async with open_session(config):
            pass
    except Exception:  # transport-level failure; the run manager reports it as an unavailable server
        failed = True
    assert failed
