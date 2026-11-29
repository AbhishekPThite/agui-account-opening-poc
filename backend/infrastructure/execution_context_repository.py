"""PostgreSQL adapter for durable workflow execution metadata."""
from __future__ import annotations

from typing import Any

from workflow_platform.contracts import WorkflowContext


class PostgresExecutionContextRepository:
    """Persist thread ownership and workflow-version metadata in PostgreSQL.

    The repository accepts the already-open psycopg async pool used by the
    LangGraph checkpointer, avoiding a second pool and keeping both stores on
    the same database lifecycle.
    """

    def __init__(self, pool: Any) -> None:
        if pool is None:
            raise ValueError("A configured PostgreSQL connection pool is required")
        self._pool = pool

    async def initialize(self) -> None:
        """Create the platform metadata table if it does not already exist."""
        async with self._pool.connection() as connection:
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS workflow_execution_contexts (
                    thread_id TEXT PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    workflow_version TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    correlation_id TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    async def create(self, context: WorkflowContext) -> bool:
        async with self._pool.connection() as connection:
            cursor = await connection.execute(
                """
                INSERT INTO workflow_execution_contexts (
                    thread_id, workflow_id, workflow_version, run_id,
                    actor_id, tenant_id, correlation_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (thread_id) DO NOTHING
                RETURNING thread_id
                """,
                self._values(context),
            )
            return await cursor.fetchone() is not None

    async def get(self, thread_id: str) -> WorkflowContext | None:
        async with self._pool.connection() as connection:
            cursor = await connection.execute(
                """
                SELECT workflow_id, workflow_version, thread_id, run_id,
                       actor_id, tenant_id, correlation_id
                FROM workflow_execution_contexts
                WHERE thread_id = %s
                """,
                (thread_id,),
            )
            row = await cursor.fetchone()

        if row is None:
            return None
        return WorkflowContext(
            workflow_id=row["workflow_id"],
            workflow_version=row["workflow_version"],
            thread_id=row["thread_id"],
            run_id=row["run_id"],
            actor_id=row["actor_id"],
            tenant_id=row["tenant_id"],
            correlation_id=row["correlation_id"],
        )

    async def update(self, context: WorkflowContext) -> bool:
        async with self._pool.connection() as connection:
            cursor = await connection.execute(
                """
                UPDATE workflow_execution_contexts
                SET run_id = %s,
                    correlation_id = %s,
                    updated_at = CURRENT_TIMESTAMP
                WHERE thread_id = %s
                  AND workflow_id = %s
                  AND workflow_version = %s
                  AND actor_id = %s
                  AND tenant_id = %s
                RETURNING thread_id
                """,
                (
                    context.run_id,
                    context.correlation_id,
                    context.thread_id,
                    context.workflow_id,
                    context.workflow_version,
                    context.actor_id,
                    context.tenant_id,
                ),
            )
            return await cursor.fetchone() is not None

    @staticmethod
    def _values(context: WorkflowContext) -> tuple[str, ...]:
        return (
            context.thread_id,
            context.workflow_id,
            context.workflow_version,
            context.run_id,
            context.actor_id,
            context.tenant_id,
            context.correlation_id,
        )
