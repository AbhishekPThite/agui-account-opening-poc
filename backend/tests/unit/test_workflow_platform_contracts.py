from dataclasses import FrozenInstanceError

import pytest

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


def test_workflow_context_captures_platform_metadata():
    context = make_context()

    assert context.workflow_id == "account-opening"
    assert context.workflow_version == "1.0.0"
    assert context.thread_id == "thread-123"
    assert context.run_id == "run-456"
    assert context.actor_id == "advisor-789"
    assert context.tenant_id == "wealth"
    assert context.correlation_id == "corr-abc"


@pytest.mark.parametrize(
    "field",
    [
        "workflow_id",
        "workflow_version",
        "thread_id",
        "run_id",
        "actor_id",
        "tenant_id",
        "correlation_id",
    ],
)
@pytest.mark.parametrize("value", ["", "   ", None])
def test_workflow_context_rejects_missing_identifiers(field, value):
    with pytest.raises(ValueError, match=field):
        make_context(**{field: value})


def test_workflow_context_is_immutable():
    context = make_context()

    with pytest.raises(FrozenInstanceError):
        context.run_id = "another-run"


def test_workflow_execution_result_has_safe_empty_output_default():
    result = WorkflowExecutionResult(
        workflow_id="account-opening",
        workflow_version="1.0.0",
        thread_id="thread-123",
        run_id="run-456",
        status="COMPLETED",
    )

    assert result.output == {}


def test_workflow_contracts_do_not_require_langgraph_types():
    # The protocols are structural: concrete workflow/runtime adapters can
    # implement them without inheriting from platform base classes.
    class ExampleDefinition:
        workflow_id = "example"
        version = "1.0.0"
        state_schema = dict

        def build(self, dependencies):
            return object()

    definition = ExampleDefinition()
    assert isinstance(definition, WorkflowDefinition)
    assert callable(definition.build)
    assert WorkflowRuntime.__name__ == "WorkflowRuntime"
