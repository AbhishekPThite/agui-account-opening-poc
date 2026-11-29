import unittest
from contextlib import asynccontextmanager

from infrastructure.execution_context_repository import (
    PostgresExecutionContextRepository,
)
from workflow_platform.contracts import WorkflowContext


def make_context(**overrides):
    values = {
        "workflow_id": "account-opening",
        "workflow_version": "1.0.0",
        "thread_id": "thread-1",
        "run_id": "run-1",
        "actor_id": "advisor-1",
        "tenant_id": "wealth",
        "correlation_id": "corr-1",
    }
    values.update(overrides)
    return WorkflowContext(**values)


class FakeCursor:
    def __init__(self, row):
        self.row = row

    async def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self):
        self.calls = []
        self.next_row = None

    async def execute(self, query, params=None):
        self.calls.append((query, params))
        return FakeCursor(self.next_row)


class FakePool:
    def __init__(self):
        self.connection_instance = FakeConnection()

    @asynccontextmanager
    async def connection(self):
        yield self.connection_instance


class PostgresExecutionContextRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = FakePool()
        self.repository = PostgresExecutionContextRepository(self.pool)

    async def test_initialize_creates_context_table(self):
        await self.repository.initialize()

        query, params = self.pool.connection_instance.calls[0]
        self.assertIn("CREATE TABLE IF NOT EXISTS workflow_execution_contexts", query)
        self.assertIsNone(params)

    async def test_create_uses_conflict_safe_insert(self):
        self.pool.connection_instance.next_row = {"thread_id": "thread-1"}

        created = await self.repository.create(make_context())

        query, params = self.pool.connection_instance.calls[0]
        self.assertIn("ON CONFLICT (thread_id) DO NOTHING", query)
        self.assertEqual(params[0], "thread-1")
        self.assertTrue(created)

    async def test_get_reconstructs_workflow_context(self):
        self.pool.connection_instance.next_row = {
            "workflow_id": "account-opening",
            "workflow_version": "1.0.0",
            "thread_id": "thread-1",
            "run_id": "run-2",
            "actor_id": "advisor-1",
            "tenant_id": "wealth",
            "correlation_id": "corr-2",
        }

        context = await self.repository.get("thread-1")

        self.assertEqual(context, make_context(run_id="run-2", correlation_id="corr-2"))

    async def test_update_is_guarded_by_immutable_ownership_fields(self):
        self.pool.connection_instance.next_row = {"thread_id": "thread-1"}

        updated = await self.repository.update(make_context(run_id="run-2"))

        query, params = self.pool.connection_instance.calls[0]
        self.assertIn("workflow_version = %s", query)
        self.assertIn("actor_id = %s", query)
        self.assertIn("tenant_id = %s", query)
        self.assertEqual(params[0], "run-2")
        self.assertTrue(updated)


if __name__ == "__main__":
    unittest.main()
