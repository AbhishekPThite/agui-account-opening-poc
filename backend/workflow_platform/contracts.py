"""Technology-light contracts shared by workflow implementations.

These interfaces intentionally avoid importing LangGraph, FastAPI or AG-UI.
Adapters can implement them while business workflows retain ownership of
their graph topology, state schema and domain rules.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol


@dataclass(frozen=True)
class WorkflowContext:
    """Trusted platform metadata for one workflow execution thread."""

    workflow_id: str
    workflow_version: str
    thread_id: str
    run_id: str
    actor_id: str
    tenant_id: str
    correlation_id: str

    def __post_init__(self) -> None:
        """Reject missing identifiers before they reach persistence/runtime."""
        for name in (
            "workflow_id",
            "workflow_version",
            "thread_id",
            "run_id",
            "actor_id",
            "tenant_id",
            "correlation_id",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")


class WorkflowDefinition(Protocol):
    """A versioned business workflow that can build its execution graph."""

    workflow_id: str
    version: str
    state_schema: type

    def build(self, dependencies: Any) -> Any:
        """Build and return the workflow graph using explicit dependencies."""
        ...


@dataclass(frozen=True)
class WorkflowExecutionResult:
    """Normalized result returned by a platform runtime invocation."""

    workflow_id: str
    workflow_version: str
    thread_id: str
    run_id: str
    status: str
    output: Mapping[str, Any] = field(default_factory=dict)


class WorkflowRuntime(Protocol):
    """Channel-neutral interface for starting, resuming and inspecting runs."""

    def register(self, definition: WorkflowDefinition) -> None:
        """Register one workflow definition/version."""
        ...

    async def start(
        self,
        workflow_id: str,
        context: WorkflowContext,
        input: Mapping[str, Any],
    ) -> WorkflowExecutionResult:
        """Start a new execution using a registered workflow."""
        ...

    async def resume(
        self,
        context: WorkflowContext,
        input: Mapping[str, Any],
    ) -> WorkflowExecutionResult:
        """Resume an existing execution using its persisted thread context."""
        ...

    async def get_status(
        self,
        thread_id: str,
        actor_id: str,
        tenant_id: str,
    ) -> WorkflowExecutionResult:
        """Return status only after checking the caller's trusted ownership identity."""
        ...
