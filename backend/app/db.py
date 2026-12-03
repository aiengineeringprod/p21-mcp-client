"""Engine construction and schema. Each DDL statement runs separately (asyncpg rejects multi-statement SQL)."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

RUN_STATUS_CHECK = (
    "'queued','running','completed','budget_exhausted','timed_out','cancelled','failed','unknown_outcome'"
)
SCHEMA_STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS runs_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      purpose varchar(200) NOT NULL,
      goal varchar(500) NOT NULL,
      servers text[] NOT NULL DEFAULT '{{}}',
      status varchar(24) NOT NULL CHECK (status IN ({RUN_STATUS_CHECK})),
      final_answer text NOT NULL DEFAULT '',
      error_code varchar(64),
      steps integer NOT NULL DEFAULT 0 CHECK (steps >= 0),
      max_steps integer NOT NULL CHECK (max_steps BETWEEN 1 AND 8),
      deadline_seconds real NOT NULL CHECK (deadline_seconds > 0),
      policy_version varchar(40) NOT NULL,
      idempotency_key varchar(128),
      request_hash char(64) NOT NULL,
      created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL,
      finished_at timestamptz,
      CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, idempotency_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_events_v1 (
      id bigserial PRIMARY KEY,
      run_id uuid NOT NULL REFERENCES runs_v1(id) ON DELETE CASCADE,
      seq integer NOT NULL CHECK (seq >= 1),
      kind varchar(40) NOT NULL,
      payload jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_run_event_seq UNIQUE (run_id, seq)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events_v1 (
      id bigserial PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      action varchar(40) NOT NULL,
      resource varchar(160) NOT NULL,
      outcome varchar(40) NOT NULL,
      policy_version varchar(40) NOT NULL,
      detail jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at timestamptz NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_runs_tenant_created ON runs_v1 (tenant_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_audit_tenant_created ON audit_events_v1 (tenant_id, created_at DESC)",
)


def create_engine_for(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, pool_size=5, max_overflow=5, pool_pre_ping=True)


async def initialize_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(text(statement))


async def database_ready(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return True
