"""Platform registration definition for the Account Opening workflow."""
from __future__ import annotations

from typing import Any

from workflow.state import AccountOpeningState
from workflow.graph import build_graph
from workflow_platform.contracts import WorkflowDefinition
from workflow_platform.dependencies import WorkflowDependencies


class AccountOpeningWorkflow:
    """Versioned adapter around the existing Account Opening LangGraph.

    Business nodes, state and routing remain in the existing workflow package.
    This definition only supplies the platform's graph-construction contract.
    """

    workflow_id = "account-opening"
    version = "1.0.0"
    state_schema = AccountOpeningState

    def build(self, dependencies: WorkflowDependencies) -> Any:
        services = dependencies.services
        return build_graph(
            checkpointer_override=dependencies.checkpointer,
            client_api=services.get("client_api"),
            draft_api=services.get("draft_api"),
        )
