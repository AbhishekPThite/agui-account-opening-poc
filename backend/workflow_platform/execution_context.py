"""Repository contracts and in-memory adapter for workflow execution metadata."""
from __future__ import annotations

from typing import Dict, Protocol

from workflow_platform.contracts import WorkflowContext


class ExecutionContextRepository(Protocol):
    """Durable lookup contract for the metadata associated with a graph thread."""

    async def create(self, context: WorkflowContext) -> bool:
        """Create a thread association; return False if the thread already exists."""
        ...

    async def get(self, thread_id: str) -> WorkflowContext | None:
        """Return the latest context for a thread, if it exists."""
        ...

    async def update(self, context: WorkflowContext) -> bool:
        """Update run metadata only when immutable ownership fields still match."""
        ...


class InMemoryExecutionContextRepository:
    """Process-local repository for tests and explicitly non-durable development."""

    def __init__(self) -> None:
        self._contexts: Dict[str, WorkflowContext] = {}

    async def create(self, context: WorkflowContext) -> bool:
        if context.thread_id in self._contexts:
            return False
        self._contexts[context.thread_id] = context
        return True

    async def get(self, thread_id: str) -> WorkflowContext | None:
        return self._contexts.get(thread_id)

    async def update(self, context: WorkflowContext) -> bool:
        current = self._contexts.get(context.thread_id)
        if current is None:
            return False
        if not self._same_owner(current, context):
            return False
        self._contexts[context.thread_id] = context
        return True

    @staticmethod
    def _same_owner(
        current: WorkflowContext,
        candidate: WorkflowContext,
    ) -> bool:
        return (
            current.workflow_id == candidate.workflow_id
            and current.workflow_version == candidate.workflow_version
            and current.actor_id == candidate.actor_id
            and current.tenant_id == candidate.tenant_id
        )
