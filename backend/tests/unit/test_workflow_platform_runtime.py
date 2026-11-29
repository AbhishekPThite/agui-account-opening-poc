import unittest
from types import SimpleNamespace

from langgraph.types import Command

from workflow_platform.contracts import WorkflowContext
from workflow_platform.dependencies import WorkflowDependencies
from workflow_platform.execution_context import InMemoryExecutionContextRepository
from workflow_platform.graph_factory import GraphBuildError, GraphFactory
from workflow_platform.registry import WorkflowNotFoundError, WorkflowRegistry
from workflow_platform.runtime import (
    LangGraphWorkflowRuntime,
    WorkflowContextMismatchError,
    WorkflowExecutionNotFoundError,
    WorkflowThreadConflictError,
)


class FakeGraph:
    def __init__(self):
        self.invocations = []
        self.snapshot = SimpleNamespace(values={"answer": 42}, next=(), tasks=())

    async def ainvoke(self, input, config):
        self.invocations.append((input, config))
        if isinstance(input, Command):
            return {"resumed": input.resume}
        return {"received": input}

    async def aget_state(self, config):
        self.last_state_config = config
        return self.snapshot


class FakeWorkflow:
    workflow_id = "example"
    version = "1.0.0"
    state_schema = dict

    def __init__(self, graph=None):
        self.graph = graph or FakeGraph()
        self.build_count = 0
        self.received_dependencies = None

    def build(self, dependencies):
        self.build_count += 1
        self.received_dependencies = dependencies
        return self.graph


def make_context(**overrides):
    values = {
        "workflow_id": "example",
        "workflow_version": "1.0.0",
        "thread_id": "thread-1",
        "run_id": "run-1",
        "actor_id": "advisor-1",
        "tenant_id": "wealth",
        "correlation_id": "corr-1",
    }
    values.update(overrides)
    return WorkflowContext(**values)


class GraphFactoryTests(unittest.TestCase):
    def test_builds_graph_once_per_workflow_version(self):
        workflow = FakeWorkflow()
        factory = GraphFactory()

        first = factory.get_graph(workflow)
        second = factory.get_graph(workflow)

        self.assertIs(first, second)
        self.assertEqual(workflow.build_count, 1)

    def test_passes_explicit_dependencies_to_definition(self):
        dependencies = WorkflowDependencies(services={"client_api": object()})
        workflow = FakeWorkflow()
        factory = GraphFactory(dependencies)

        factory.get_graph(workflow)

        self.assertIs(workflow.received_dependencies, dependencies)

    def test_rejects_non_executable_graph(self):
        class InvalidWorkflow(FakeWorkflow):
            def build(self, dependencies):
                return object()

        with self.assertRaises(GraphBuildError):
            GraphFactory().get_graph(InvalidWorkflow())

    def test_invalidate_and_clear_drop_cached_graphs(self):
        workflow = FakeWorkflow()
        factory = GraphFactory()
        factory.get_graph(workflow)

        self.assertTrue(factory.invalidate("example", "1.0.0"))
        self.assertFalse(factory.invalidate("example", "1.0.0"))
        factory.get_graph(workflow)
        factory.clear()
        self.assertEqual(workflow.build_count, 2)


class LangGraphWorkflowRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.registry = WorkflowRegistry()
        self.workflow = FakeWorkflow()
        self.registry.register(self.workflow)
        self.factory = GraphFactory()
        self.repository = InMemoryExecutionContextRepository()
        self.runtime = LangGraphWorkflowRuntime(
            self.registry,
            self.factory,
            self.repository,
        )

    async def test_resolve_graph_returns_registered_compiled_graph(self):
        graph = self.runtime.resolve_graph("example", "1.0.0")

        self.assertIs(graph, self.workflow.graph)
        self.assertIs(self.runtime.resolve_graph("example", "1.0.0"), graph)
        self.assertEqual(self.workflow.build_count, 1)

    async def test_start_invokes_graph_with_thread_and_platform_metadata(self):
        context = make_context()

        result = await self.runtime.start("example", context, {"question": "hello"})

        self.assertEqual(result.status, "COMPLETED")
        self.assertEqual(result.output, {"received": {"question": "hello"}})
        input_value, config = self.workflow.graph.invocations[0]
        self.assertEqual(input_value, {"question": "hello"})
        self.assertEqual(config["configurable"]["thread_id"], "thread-1")
        self.assertEqual(config["metadata"]["workflow_id"], "example")
        self.assertEqual(config["metadata"]["workflow_version"], "1.0.0")
        self.assertEqual(config["metadata"]["correlation_id"], "corr-1")
        self.assertEqual(await self.repository.get("thread-1"), context)

    async def test_start_rejects_workflow_id_context_mismatch(self):
        with self.assertRaises(WorkflowContextMismatchError):
            await self.runtime.start("lending", make_context(), {})

    async def test_start_rejects_reusing_a_thread(self):
        context = make_context()
        await self.runtime.start("example", context, {})

        with self.assertRaises(WorkflowThreadConflictError):
            await self.runtime.start("example", context, {})

    async def test_resume_uses_langgraph_command_resume_and_updates_run_context(self):
        context = make_context()
        await self.runtime.start("example", context, {})
        resumed_context = make_context(run_id="run-2", correlation_id="corr-2")

        result = await self.runtime.resume(resumed_context, {"approved": True})

        self.assertEqual(result.status, "COMPLETED")
        command, config = self.workflow.graph.invocations[1]
        self.assertIsInstance(command, Command)
        self.assertEqual(command.resume, {"approved": True})
        self.assertEqual(config["configurable"]["thread_id"], "thread-1")
        self.assertEqual(await self.repository.get("thread-1"), resumed_context)
        latest = await self.runtime.get_status("thread-1", "advisor-1", "wealth")
        self.assertEqual(latest.run_id, "run-2")

    async def test_resume_recovers_after_runtime_recreation(self):
        context = make_context()
        await self.runtime.start("example", context, {})

        restarted_runtime = LangGraphWorkflowRuntime(
            self.registry,
            self.factory,
            self.repository,
        )
        resumed_context = make_context(run_id="run-after-restart")

        result = await restarted_runtime.resume(
            resumed_context,
            {"approved": True},
        )

        self.assertEqual(result.status, "COMPLETED")
        self.assertEqual(result.run_id, "run-after-restart")
        status = await restarted_runtime.get_status("thread-1", "advisor-1", "wealth")
        self.assertEqual(status.run_id, "run-after-restart")

    async def test_second_runtime_cannot_start_existing_thread(self):
        context = make_context()
        await self.runtime.start("example", context, {})
        another_runtime = LangGraphWorkflowRuntime(
            self.registry,
            self.factory,
            self.repository,
        )

        with self.assertRaises(WorkflowThreadConflictError):
            await another_runtime.start("example", context, {})

    async def test_resume_rejects_unknown_thread(self):
        with self.assertRaises(WorkflowExecutionNotFoundError):
            await self.runtime.resume(make_context(), {"approved": True})

    async def test_resume_rejects_different_actor_or_tenant(self):
        original = make_context()
        await self.runtime.start("example", original, {})

        with self.assertRaises(WorkflowContextMismatchError):
            await self.runtime.resume(
                make_context(actor_id="another-advisor", run_id="run-2"),
                {"approved": True},
            )

        with self.assertRaises(WorkflowContextMismatchError):
            await self.runtime.resume(
                make_context(tenant_id="another-tenant", run_id="run-2"),
                {"approved": True},
            )

    async def test_resume_requires_exact_workflow_version(self):
        original = make_context()
        await self.runtime.start("example", original, {})

        with self.assertRaises(WorkflowNotFoundError):
            await self.runtime.resume(
                make_context(workflow_version="2.0.0", run_id="run-2"),
                {"approved": True},
            )

    async def test_status_reads_persisted_context_and_checkpoint_snapshot(self):
        context = make_context()
        await self.runtime.start("example", context, {})

        result = await self.runtime.get_status("thread-1", "advisor-1", "wealth")

        self.assertEqual(result.status, "COMPLETED")
        self.assertEqual(result.output, {"answer": 42})

    async def test_status_reports_interrupted_snapshot(self):
        context = make_context()
        await self.runtime.start("example", context, {})
        self.workflow.graph.snapshot = SimpleNamespace(
            values={"pending": True},
            next=("approval",),
            tasks=(SimpleNamespace(interrupts=(object(),)),),
        )

        result = await self.runtime.get_status("thread-1", "advisor-1", "wealth")

        self.assertEqual(result.status, "INTERRUPTED")

    async def test_status_rejects_unknown_thread(self):
        with self.assertRaises(WorkflowExecutionNotFoundError):
            await self.runtime.get_status("unknown-thread", "advisor-1", "wealth")

    async def test_status_rejects_different_actor_or_tenant(self):
        await self.runtime.start("example", make_context(), {})

        with self.assertRaises(WorkflowContextMismatchError):
            await self.runtime.get_status("thread-1", "another-advisor", "wealth")

        with self.assertRaises(WorkflowContextMismatchError):
            await self.runtime.get_status("thread-1", "advisor-1", "another-tenant")


if __name__ == "__main__":
    unittest.main()
