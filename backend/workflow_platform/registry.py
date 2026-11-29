"""In-memory registry for versioned business workflow definitions.

The registry stores definitions, not compiled graphs. Graph construction is
left to the runtime so dependencies and lifecycle remain explicit.
"""
from __future__ import annotations

from typing import Dict, Tuple

from workflow_platform.contracts import WorkflowDefinition


class WorkflowRegistryError(Exception):
    """Base exception for workflow registry failures."""


class DuplicateWorkflowError(WorkflowRegistryError):
    """Raised when a workflow ID/version is registered more than once."""


class WorkflowNotFoundError(WorkflowRegistryError):
    """Raised when an exact workflow ID/version cannot be resolved."""


class WorkflowRegistry:
    """Register and resolve workflow definitions by exact ID and version."""

    def __init__(self) -> None:
        self._definitions: Dict[Tuple[str, str], WorkflowDefinition] = {}

    def register(self, definition: WorkflowDefinition) -> None:
        """Register a workflow definition after validating its contract."""
        workflow_id = getattr(definition, "workflow_id", None)
        version = getattr(definition, "version", None)
        state_schema = getattr(definition, "state_schema", None)
        build = getattr(definition, "build", None)

        if not isinstance(workflow_id, str) or not workflow_id.strip():
            raise ValueError("workflow_id must be a non-empty string")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("version must be a non-empty string")
        if not isinstance(state_schema, type):
            raise ValueError("state_schema must be a type")
        if not callable(build):
            raise ValueError("workflow definition must provide a callable build()")

        key = (workflow_id, version)
        if key in self._definitions:
            raise DuplicateWorkflowError(
                f"Workflow '{workflow_id}' version '{version}' is already registered"
            )

        self._definitions[key] = definition

    def get(self, workflow_id: str, version: str) -> WorkflowDefinition:
        """Resolve an exact workflow ID/version pair; never guess a version."""
        key = (workflow_id, version)
        try:
            return self._definitions[key]
        except KeyError as exc:
            raise WorkflowNotFoundError(
                f"Workflow '{workflow_id}' version '{version}' is not registered"
            ) from exc

    def versions(self, workflow_id: str) -> tuple[str, ...]:
        """Return registered versions for an ID in deterministic order."""
        return tuple(
            sorted(
                version
                for registered_id, version in self._definitions
                if registered_id == workflow_id
            )
        )

    def contains(self, workflow_id: str, version: str) -> bool:
        """Return whether the exact workflow ID/version is registered."""
        return (workflow_id, version) in self._definitions

    def __len__(self) -> int:
        return len(self._definitions)
