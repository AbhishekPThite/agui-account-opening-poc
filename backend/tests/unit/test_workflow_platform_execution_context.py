import unittest

from workflow_platform.contracts import WorkflowContext
from workflow_platform.execution_context import InMemoryExecutionContextRepository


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


class InMemoryExecutionContextRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repository = InMemoryExecutionContextRepository()

    async def test_create_and_get_context(self):
        context = make_context()

        self.assertTrue(await self.repository.create(context))
        self.assertEqual(await self.repository.get("thread-1"), context)

    async def test_create_rejects_duplicate_thread(self):
        context = make_context()
        self.assertTrue(await self.repository.create(context))

        self.assertFalse(await self.repository.create(context))

    async def test_update_changes_run_metadata(self):
        original = make_context()
        updated = make_context(run_id="run-2", correlation_id="corr-2")
        await self.repository.create(original)

        self.assertTrue(await self.repository.update(updated))
        self.assertEqual(await self.repository.get("thread-1"), updated)

    async def test_update_rejects_changed_owner_or_workflow_version(self):
        original = make_context()
        await self.repository.create(original)

        candidates = (
            make_context(actor_id="another-advisor"),
            make_context(tenant_id="another-tenant"),
            make_context(workflow_version="2.0.0"),
            make_context(workflow_id="lending"),
        )
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                self.assertFalse(await self.repository.update(candidate))

        self.assertEqual(await self.repository.get("thread-1"), original)

    async def test_update_returns_false_for_unknown_thread(self):
        self.assertFalse(await self.repository.update(make_context()))


if __name__ == "__main__":
    unittest.main()
