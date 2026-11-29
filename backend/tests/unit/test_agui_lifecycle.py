import unittest
from unittest.mock import patch

from starlette.requests import Request

from presentation.agui_lifecycle import (
    AguiExecutionContextConflict,
    persist_agui_execution_context,
    resolve_trusted_identity,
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


    def _request(self):
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": "/agent",
                "headers": [],
                "query_string": b"",
            }
        )

    def test_identity_comes_from_backend_principal(self):
        request = self._request()
        request.state.principal = {
            "actor_id": "authenticated-advisor",
            "tenant_id": "authenticated-tenant",
        }

        self.assertEqual(
            resolve_trusted_identity(request),
            ("authenticated-advisor", "authenticated-tenant"),
        )

    def test_identity_can_come_from_upstream_auth_state_fields(self):
        request = self._request()
        request.state.actor_id = "advisor-from-middleware"
        request.state.tenant_id = "tenant-from-middleware"

        self.assertEqual(
            resolve_trusted_identity(request),
            ("advisor-from-middleware", "tenant-from-middleware"),
        )

    def test_development_identity_requires_explicit_opt_in(self):
        request = self._request()
        environment = {
            "AGUI_DEV_IDENTITY_ENABLED": "true",
            "AGUI_DEV_ACTOR_ID": "local-advisor",
            "AGUI_DEV_TENANT_ID": "local-tenant",
        }
        with patch.dict("os.environ", environment, clear=False):
            self.assertEqual(
                resolve_trusted_identity(request),
                ("local-advisor", "local-tenant"),
            )

    def test_missing_trusted_identity_is_rejected_by_default(self):
        request = self._request()
        with patch.dict("os.environ", {"AGUI_DEV_IDENTITY_ENABLED": "false"}):
            with self.assertRaises(Exception) as raised:
                resolve_trusted_identity(request)

        self.assertEqual(getattr(raised.exception, "status_code", None), 401)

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
