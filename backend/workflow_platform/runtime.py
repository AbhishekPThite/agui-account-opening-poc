"""LangGraph-backed implementation of the platform workflow runtime."""
from __future__ import annotations

from typing import Any, Mapping

from langgraph.types import Command

from workflow_platform.contracts import (
    WorkflowContext,
    WorkflowDefinition,
    WorkflowExecutionResult,
)
from workflow_platform.execution_context import (
    ExecutionContextRepository,
    InMemoryExecutionContextRepository,
)
from workflow_platform.graph_factory import GraphFactory
from workflow_platform.registry import WorkflowRegistry


class WorkflowRuntimeError(RuntimeError):
    """Base exception for workflow runtime failures."""


class WorkflowContextMismatchError(WorkflowRuntimeError):
    """Raised when an invocation's context does not match its workflow."""


class WorkflowThreadConflictError(WorkflowRuntimeError):
    """Raised when a thread is started more than once."""


class WorkflowExecutionNotFoundError(WorkflowRuntimeError):
    """Raised when no persisted context or checkpoint exists for a thread."""


class LangGraphWorkflowRuntime:
    """Execute registered workflows using persisted platform execution metadata.

    The repository is authoritative for thread ownership and workflow version.
    LangGraph remains authoritative for the workflow graph checkpoint itself.
    """

    def __init__(
        self,
        registry: WorkflowRegistry,
        graph_factory: GraphFactory,
        execution_context_repository: ExecutionContextRepository | None = None,
    ) -> None:
        self._registry = registry
        self._graph_factory = graph_factory
        self._execution_contexts = (
            execution_context_repository or InMemoryExecutionContextRepository()
        )

    def register(self, definition: WorkflowDefinition) -> None:
        self._registry.register(definition)

    def resolve_graph(self, workflow_id: str, workflow_version: str) -> Any:
        """Return the compiled graph for a transport adapter such as AG-UI.

        The adapter owns streaming/invocation in this integration mode; the
        platform still owns exact definition resolution and graph construction.
        Other callers should prefer start()/resume() so lifecycle metadata is
        persisted and authorization checks are applied centrally.
        """
        definition = self._registry.get(workflow_id, workflow_version)
        return self._graph_factory.get_graph(definition)

    def _resolve(self, context: WorkflowContext):
        return self._registry.get(context.workflow_id, context.workflow_version)

    @staticmethod
    def _config(context: WorkflowContext) -> dict[str, Any]:
        return {
            "configurable": {"thread_id": context.thread_id},
            "metadata": {
                "workflow_id": context.workflow_id,
                "workflow_version": context.workflow_version,
                "run_id": context.run_id,
                "actor_id": context.actor_id,
                "tenant_id": context.tenant_id,
                "correlation_id": context.correlation_id,
            },
        }

    @staticmethod
    def _result(
        context: WorkflowContext,
        status: str,
        output: Mapping[str, Any] | None = None,
    ) -> WorkflowExecutionResult:
        return WorkflowExecutionResult(
            workflow_id=context.workflow_id,
            workflow_version=context.workflow_version,
            thread_id=context.thread_id,
            run_id=context.run_id,
            status=status,
            output=dict(output or {}),
        )

    @staticmethod
    def _assert_same_owner(
        persisted: WorkflowContext,
        supplied: WorkflowContext,
    ) -> None:
        if (
            persisted.workflow_id != supplied.workflow_id
            or persisted.workflow_version != supplied.workflow_version
            or persisted.actor_id != supplied.actor_id
            or persisted.tenant_id != supplied.tenant_id
        ):
            raise WorkflowContextMismatchError(
                "A thread cannot be accessed with a different workflow, version, actor or tenant"
            )

    async def start(
        self,
        workflow_id: str,
        context: WorkflowContext,
        input: Mapping[str, Any],
    ) -> WorkflowExecutionResult:
        if workflow_id != context.workflow_id:
            raise WorkflowContextMismatchError(
                "workflow_id argument must match context.workflow_id"
            )
        definition = self._resolve(context)
        graph = self._graph_factory.get_graph(definition)

        # Reserve the thread before invoking the graph. This is atomic in the
        # repository, preventing duplicate starts across runtime instances.
        if not await self._execution_contexts.create(context):
            raise WorkflowThreadConflictError(
                f"Thread '{context.thread_id}' already has an execution context; "
                "use resume() to continue it"
            )

        # Keep the context even when invocation raises: a checkpoint may have
        # been written before the exception, so blindly restarting is unsafe.
        output = await graph.ainvoke(dict(input), config=self._config(context))
        status = "INTERRUPTED" if output and "__interrupt__" in output else "COMPLETED"
        return self._result(context, status, output)

    async def resume(
        self,
        context: WorkflowContext,
        input: Mapping[str, Any],
    ) -> WorkflowExecutionResult:
        # Exact registry resolution prevents silently resuming on another version.
        definition = self._resolve(context)
        persisted = await self._execution_contexts.get(context.thread_id)
        if persisted is None:
            raise WorkflowExecutionNotFoundError(
                f"Thread '{context.thread_id}' has no persisted execution context"
            )
        self._assert_same_owner(persisted, context)

        if not await self._execution_contexts.update(context):
            raise WorkflowContextMismatchError(
                "Execution context changed while the resume request was being authorized"
            )

        graph = self._graph_factory.get_graph(definition)
        output = await graph.ainvoke(
            Command(resume=dict(input)),
            config=self._config(context),
        )
        status = "INTERRUPTED" if output and "__interrupt__" in output else "COMPLETED"
        return self._result(context, status, output)

    async def get_status(
        self,
        thread_id: str,
        actor_id: str,
        tenant_id: str,
    ) -> WorkflowExecutionResult:
        context = await self._execution_contexts.get(thread_id)
        if context is None:
            raise WorkflowExecutionNotFoundError(
                f"Thread '{thread_id}' has no persisted execution context"
            )
        if context.actor_id != actor_id or context.tenant_id != tenant_id:
            raise WorkflowContextMismatchError(
                "A thread's status cannot be read by a different actor or tenant"
            )

        definition = self._resolve(context)
        graph = self._graph_factory.get_graph(definition)
        get_state = getattr(graph, "aget_state", None)
        if not callable(get_state):
            raise WorkflowRuntimeError("Compiled graph does not support aget_state()")

        snapshot = await get_state(self._config(context))
        if snapshot is None:
            raise WorkflowExecutionNotFoundError(
                f"No checkpoint found for thread '{thread_id}'"
            )

        tasks = getattr(snapshot, "tasks", ()) or ()
        interrupted = any(getattr(task, "interrupts", ()) for task in tasks)
        next_nodes = getattr(snapshot, "next", ()) or ()
        status = "INTERRUPTED" if interrupted else ("RUNNING" if next_nodes else "COMPLETED")
        values = getattr(snapshot, "values", {}) or {}
        return self._result(context, status, values)
