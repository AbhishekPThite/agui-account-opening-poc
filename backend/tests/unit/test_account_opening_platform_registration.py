import unittest
from unittest.mock import patch

from workflow.definition import AccountOpeningWorkflow
from workflow_platform.dependencies import WorkflowDependencies
from workflow_platform.graph_factory import GraphFactory
from workflow_platform.registry import WorkflowRegistry
from workflow_platform.runtime import LangGraphWorkflowRuntime


class ExecutableGraph:
    async def ainvoke(self, input, config):
        return {"ok": True}


class AccountOpeningPlatformRegistrationTests(unittest.TestCase):
    @patch("workflow.definition.build_graph")
    def test_account_opening_is_registered_and_resolved_through_platform(
        self,
        build_graph,
    ):
        compiled_graph = ExecutableGraph()
        build_graph.return_value = compiled_graph

        checkpointer = object()
        client_api = object()
        registry = WorkflowRegistry()
        dependencies = WorkflowDependencies(
            checkpointer=checkpointer,
            services={
                "client_api": client_api,
                "draft_api": client_api,
            },
        )
        runtime = LangGraphWorkflowRuntime(
            registry=registry,
            graph_factory=GraphFactory(dependencies),
        )

        runtime.register(AccountOpeningWorkflow())
        resolved_graph = runtime.resolve_graph("account-opening", "1.0.0")

        self.assertIs(resolved_graph, compiled_graph)
        build_graph.assert_called_once_with(
            checkpointer_override=checkpointer,
            client_api=client_api,
            draft_api=client_api,
        )
        self.assertTrue(registry.contains("account-opening", "1.0.0"))


if __name__ == "__main__":
    unittest.main()
