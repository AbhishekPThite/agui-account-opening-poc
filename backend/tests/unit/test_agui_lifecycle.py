import unittest

from presentation.agui_lifecycle import (
    AguiExecutionContextConflict,
    persist_agui_execution_context,
)
from workflow_platform.execution_context import InMemoryExecutionContextRepository


class AguiLifecyclePersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repository = InMemoryExecutionContextRepository()
        self.base = {
            "workflow_id": "account-opening",
            "workflow_version": "1.0.0",
            "thread_id": "agui-thread-1",
            "run_id": "agui-run-1",
            "actor_id": "advisor-1",
            "tenant_id": "wealth",
            "correlation_id": "corr-1",
        }

    async def test_first_agui_run_creates_execution_context(self):
        context = await persist_agui_execution_context(
            self.repository,
            **self.base,
        )

        self.assertEqual(context.thread_id, "agui-thread-1")
        self.assertEqual(
            await self.repository.get("agui-thread-1"),
            context,
        )

    async def test_follow_up_run_updates_run_and_correlation_ids(self):
        await persist_agui_execution_context(self.repository, **self.base)

        next_run = {
            **self.base,
            "run_id": "agui-run-2",
            "correlation_id": "corr-2",
        }
        context = await persist_agui_execution_context(
            self.repository,
            **next_run,
        )

        self.assertEqual(context.run_id, "agui-run-2")
        self.assertEqual(context.correlation_id, "corr-2")
        self.assertEqual(
            await self.repository.get("agui-thread-1"),
            context,
        )

    async def test_thread_cannot_be_reused_by_another_actor(self):
        await persist_agui_execution_context(self.repository, **self.base)

        with self.assertRaises(AguiExecutionContextConflict):
            await persist_agui_execution_context(
                self.repository,
                **{**self.base, "actor_id": "advisor-2", "run_id": "run-2"},
            )

    async def test_thread_cannot_be_reused_by_another_tenant(self):
        await persist_agui_execution_context(self.repository, **self.base)

        with self.assertRaises(AguiExecutionContextConflict):
            await persist_agui_execution_context(
                self.repository,
                **{**self.base, "tenant_id": "another-tenant", "run_id": "run-2"},
            )

    async def test_thread_cannot_be_reused_by_another_workflow_version(self):
        await persist_agui_execution_context(self.repository, **self.base)

        with self.assertRaises(AguiExecutionContextConflict):
            await persist_agui_execution_context(
                self.repository,
                **{
                    **self.base,
                    "workflow_version": "2.0.0",
                    "run_id": "run-2",
                },
            )


if __name__ == "__main__":
    unittest.main()
