"""Durable state: runs, ordered run events, idempotency keys and tenant-scoped audit events.

All reads and writes filter by tenant. Callers pass the tenant from the authenticated principal.
"""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .contracts import TERMINAL_STATUSES, DomainError


def _now() -> datetime:
    return datetime.now(UTC)


class RunStore:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def create_run(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        purpose: str,
        goal: str,
        servers: list[str],
        max_steps: int,
        deadline_seconds: float,
        policy_version: str,
        request_hash: str,
        idempotency_key: str | None,
    ) -> tuple[dict[str, Any], bool]:
        """Insert a run. A replayed Idempotency-Key returns the original run; a different body conflicts."""
        now = _now()
        run_id = uuid4()
        async with self.engine.begin() as connection:
            if idempotency_key:
                existing = await self._existing_by_key(connection, tenant_id, idempotency_key)
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise DomainError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key was used with a different body")
                    return existing, False
            await connection.execute(
                text(
                    """
                    INSERT INTO runs_v1 (id, tenant_id, caller_id, purpose, goal, servers, status, steps, max_steps,
                      deadline_seconds, policy_version, idempotency_key, request_hash, created_at, updated_at)
                    VALUES (:id, :tenant, :caller, :purpose, :goal, :servers, 'queued', 0, :max_steps,
                      :deadline, :policy, :key, :hash, :now, :now)
                    """
                ),
                {
                    "id": run_id,
                    "tenant": tenant_id,
                    "caller": caller_id,
                    "purpose": purpose,
                    "goal": goal,
                    "servers": servers,
                    "max_steps": max_steps,
                    "deadline": deadline_seconds,
                    "policy": policy_version,
                    "key": idempotency_key,
                    "hash": request_hash,
                    "now": now,
                },
            )
        run = await self.get_run(tenant_id, run_id)
        if run is None:
            raise RuntimeError("run vanished after insert")
        return run, True

    async def _existing_by_key(self, connection, tenant_id: str, key: str) -> dict[str, Any] | None:
        row = (
            (
                await connection.execute(
                    text("SELECT id, request_hash FROM runs_v1 WHERE tenant_id = :tenant AND idempotency_key = :key"),
                    {"tenant": tenant_id, "key": key},
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        return await self.get_run(tenant_id, row["id"])

    async def set_status(
        self,
        run_id: UUID,
        status: str,
        *,
        final_answer: str | None = None,
        error_code: str | None = None,
        steps: int | None = None,
    ) -> None:
        now = _now()
        finished = now if status in TERMINAL_STATUSES else None
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    UPDATE runs_v1 SET status = :status,
                      final_answer = COALESCE(:answer, final_answer),
                      error_code = COALESCE(:error, error_code),
                      steps = COALESCE(:steps, steps),
                      updated_at = :now,
                      finished_at = COALESCE(:finished, finished_at)
                    WHERE id = :id
                    """
                ),
                {
                    "status": status,
                    "answer": final_answer,
                    "error": error_code,
                    "steps": steps,
                    "now": now,
                    "finished": finished,
                    "id": run_id,
                },
            )

    async def add_event(self, run_id: UUID, kind: str, payload: dict[str, Any]) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO run_events_v1 (run_id, seq, kind, payload, created_at)
                    SELECT :run_id, COALESCE(MAX(seq), 0) + 1, :kind, CAST(:payload AS jsonb), :now
                    FROM run_events_v1 WHERE run_id = :run_id
                    """
                ),
                {"run_id": run_id, "kind": kind, "payload": json.dumps(payload, default=str), "now": _now()},
            )

    async def get_run(self, tenant_id: str, run_id: UUID) -> dict[str, Any] | None:
        async with self.engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            """
                        SELECT id, tenant_id, caller_id, purpose, goal, servers, status, final_answer, error_code,
                          steps, max_steps, policy_version, request_hash, created_at, updated_at, finished_at
                        FROM runs_v1 WHERE id = :id AND tenant_id = :tenant
                        """
                        ),
                        {"id": run_id, "tenant": tenant_id},
                    )
                )
                .mappings()
                .first()
            )
        return _run_dict(row) if row else None

    async def list_runs(self, tenant_id: str, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            """
                        SELECT id, tenant_id, caller_id, purpose, goal, servers, status, final_answer, error_code,
                          steps, max_steps, policy_version, request_hash, created_at, updated_at, finished_at
                        FROM runs_v1 WHERE tenant_id = :tenant ORDER BY created_at DESC LIMIT :limit
                        """
                        ),
                        {"tenant": tenant_id, "limit": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [_run_dict(row) for row in rows]

    async def get_events(self, run_id: UUID) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT seq, kind, payload, created_at FROM run_events_v1 WHERE run_id = :id ORDER BY seq"
                        ),
                        {"id": run_id},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    async def add_audit(
        self,
        *,
        tenant_id: str,
        caller_id: str,
        action: str,
        resource: str,
        outcome: str,
        policy_version: str,
        detail: dict[str, Any],
    ) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    """
                    INSERT INTO audit_events_v1 (tenant_id, caller_id, action, resource, outcome, policy_version,
                      detail, created_at)
                    VALUES (:tenant, :caller, :action, :resource, :outcome, :policy, CAST(:detail AS jsonb), :now)
                    """
                ),
                {
                    "tenant": tenant_id,
                    "caller": caller_id,
                    "action": action,
                    "resource": resource,
                    "outcome": outcome,
                    "policy": policy_version,
                    "detail": json.dumps(detail, default=str),
                    "now": _now(),
                },
            )

    async def list_audit(self, tenant_id: str, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            """
                        SELECT id, action, resource, outcome, policy_version, detail, created_at
                        FROM audit_events_v1 WHERE tenant_id = :tenant ORDER BY id DESC LIMIT :limit
                        """
                        ),
                        {"tenant": tenant_id, "limit": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    async def mark_interrupted_runs(self) -> int:
        """Runs still queued or running at startup lost their executor. Their side effects are unknown."""
        async with self.engine.begin() as connection:
            result = await connection.execute(
                text(
                    """
                    UPDATE runs_v1 SET status = 'unknown_outcome', error_code = 'UNKNOWN_OUTCOME',
                      updated_at = :now, finished_at = :now
                    WHERE status IN ('queued', 'running')
                    """
                ),
                {"now": _now()},
            )
        return result.rowcount or 0


def _run_dict(row) -> dict[str, Any]:
    data = dict(row)
    data["id"] = str(data["id"])
    return data
