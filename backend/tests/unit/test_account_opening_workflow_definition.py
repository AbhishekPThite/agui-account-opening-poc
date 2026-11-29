import unittest
from unittest.mock import patch

from workflow.definition import AccountOpeningWorkflow
from workflow.state import AccountOpeningState
from workflow_platform.dependencies import WorkflowDependencies


class AccountOpeningWorkflowDefinitionTests(unittest.TestCase):
    def test_definition_exposes_stable_identity_and_its_business_state(self):
        definition = AccountOpeningWorkflow()

        self.assertEqual(definition.workflow_id, "account-opening")
        self.assertEqual(definition.version, "1.0.0")
        self.assertIs(definition.state_schema, AccountOpeningState)

    @patch("workflow.definition.build_graph")
    def test_build_delegates_to_existing_graph_with_explicit_dependencies(
        self,
        build_graph,
    ):
        expected_graph = object()
        build_graph.return_value = expected_graph
        checkpointer = object()
        client_api = object()
        draft_api = object()
        dependencies = WorkflowDependencies(
            checkpointer=checkpointer,
            services={
                "client_api": client_api,
                "draft_api": draft_api,
            },
        )

        graph = AccountOpeningWorkflow().build(dependencies)

        self.assertIs(graph, expected_graph)
        build_graph.assert_called_once_with(
            checkpointer_override=checkpointer,
            client_api=client_api,
            draft_api=draft_api,
        )

    @patch("workflow.definition.build_graph")
    def test_missing_optional_services_are_passed_as_none(self, build_graph):
        AccountOpeningWorkflow().build(WorkflowDependencies())

        build_graph.assert_called_once_with(
            checkpointer_override=None,
            client_api=None,
            draft_api=None,
        )


if __name__ == "__main__":
    unittest.main()
