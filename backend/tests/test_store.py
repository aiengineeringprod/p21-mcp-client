"""Durable-state tests: restart recovery and the idempotency uniqueness rule. Requires TEST_DATABASE_URL (p21_test*)."""

from uuid import UUID, uuid4

import pytest

from app.db import create_engine_for, initialize_schema
from app.store import RunStore

from .conftest import database_url

pytestmark = pytest.mark.asyncio


async def new_store():
    engine = create_engine_for(database_url())
    await initialize_schema(engine)
    return engine, RunStore(engine)


async def create(store: RunStore, tenant: str, key: str | None, body_hash: str = "h" * 64):
    return await store.create_run(
        tenant_id=tenant,
        caller_id="caller-1",
        purpose="Store test purpose",
        goal="Read the policy",
        servers=[],
        max_steps=2,
        deadline_seconds=5.0,
        policy_version="p21-policy-v1",
        request_hash=body_hash,
        idempotency_key=key,
    )


async def test_runs_left_in_flight_are_marked_unknown_outcome_on_restart():
    engine, store = await new_store()
    try:
        tenant = f"test-{uuid4().hex[:10]}"
        run, _ = await create(store, tenant, None)
        await store.set_status(UUID(run["id"]), "running")
        changed = await store.mark_interrupted_runs()
        after = await store.get_run(tenant, UUID(run["id"]))
    finally:
        await engine.dispose()
    assert changed >= 1
    assert after["status"] == "unknown_outcome" and after["error_code"] == "UNKNOWN_OUTCOME"


async def test_same_key_and_same_body_return_the_existing_run_without_a_second_row():
    engine, store = await new_store()
    try:
        tenant = f"test-{uuid4().hex[:10]}"
        first, created_first = await create(store, tenant, "key-1")
        second, created_second = await create(store, tenant, "key-1")
    finally:
        await engine.dispose()
    assert created_first is True and created_second is False
    assert first["id"] == second["id"]


async def test_the_same_key_in_another_tenant_is_a_separate_run():
    engine, store = await new_store()
    try:
        first, _ = await create(store, f"test-{uuid4().hex[:10]}", "shared-key")
        second, created = await create(store, f"test-{uuid4().hex[:10]}", "shared-key")
    finally:
        await engine.dispose()
    assert created is True and first["id"] != second["id"]
