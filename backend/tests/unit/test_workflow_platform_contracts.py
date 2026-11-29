import unittest
from dataclasses import FrozenInstanceError

from workflow_platform.contracts import (
    WorkflowContext,
    WorkflowDefinition,
    WorkflowExecutionResult,
    WorkflowRuntime,
)


def make_context(**overrides):
    values = {
        "workflow_id": "account-opening",
        "workflow_version": "1.0.0",
        "thread_id": "thread-123",
        "run_id": "run-456",
        "actor_id": "advisor-789",
        "tenant_id": "wealth",
        "correlation_id": "corr-abc",
    }
    values.update(overrides)
    return WorkflowContext(**values)


class WorkflowPlatformContractTests(unittest.TestCase):
    def test_workflow_context_captures_platform_metadata(self):
        context = make_context()

        self.assertEqual(context.workflow_id, "account-opening")
        self.assertEqual(context.workflow_version, "1.0.0")
        self.assertEqual(context.thread_id, "thread-123")
        self.assertEqual(context.run_id, "run-456")
        self.assertEqual(context.actor_id, "advisor-789")
        self.assertEqual(context.tenant_id, "wealth")
        self.assertEqual(context.correlation_id, "corr-abc")

    def test_workflow_context_rejects_missing_identifiers(self):
        fields = (
            "workflow_id",
            "workflow_version",
            "thread_id",
            "run_id",
            "actor_id",
            "tenant_id",
            "correlation_id",
        )
        for field in fields:
            for value in ("", "   ", None):
                with self.subTest(field=field, value=value):
                    with self.assertRaisesRegex(ValueError, field):
                        make_context(**{field: value})

    def test_workflow_context_is_immutable(self):
        context = make_context()

        with self.assertRaises(FrozenInstanceError):
            context.run_id = "another-run"

    def test_workflow_execution_result_has_empty_output_default(self):
        result = WorkflowExecutionResult(
            workflow_id="account-opening",
            workflow_version="1.0.0",
            thread_id="thread-123",
            run_id="run-456",
            status="COMPLETED",
        )

        self.assertEqual(result.output, {})

    def test_workflow_definition_is_a_structural_contract(self):
        class ExampleDefinition:
            workflow_id = "example"
            version = "1.0.0"
            state_schema = dict

            def build(self, dependencies):
                return object()

        definition = ExampleDefinition()
        self.assertEqual(definition.workflow_id, "example")
        self.assertTrue(callable(definition.build))
        self.assertEqual(WorkflowDefinition.__name__, "WorkflowDefinition")
        self.assertEqual(WorkflowRuntime.__name__, "WorkflowRuntime")


if __name__ == "__main__":
    unittest.main()
