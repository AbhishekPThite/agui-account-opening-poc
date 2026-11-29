"""LangGraph-backed implementation of the platform workflow runtime."""
from __future__ import annotations

from typing import Any, Dict, Mapping

from langgraph.types import Command

from workflow_platform.contracts import (
    WorkflowContext,
    WorkflowDefinition,
    WorkflowExecutionResult,
)
from workflow_platform.graph_factory import GraphFactory
from workflow_platform.registry import WorkflowRegistry


class WorkflowRuntimeError(RuntimeError):
    """Base exception for workflow runtime failures."""


class WorkflowContextMismatchError(WorkflowRuntimeError):
    """Raised when an invocation's context does not match its workflow."""


class WorkflowThreadConflictError(WorkflowRuntimeError):
    """Raised when a thread is started more than once in one runtime instance."""


class WorkflowExecutionNotFoundError(WorkflowRuntimeError):
    """Raised when this runtime cannot resolve a thread for status inspection."""


class LangGraphWorkflowRuntime:
    """Execute registered workflow definitions through compiled LangGraph graphs.

    The runtime owns graph resolution and execution metadata. It does not
    inspect or mutate workflow-specific state fields.
    """

    def __init__(
        self,
        registry: WorkflowRegistry,
        graph_factory: GraphFactory,
    ) -> None:
        self._registry = registry
        self._graph_factory = graph_factory
        self._threads: Dict[str, WorkflowContext] = {}

    def register(self, definition: WorkflowDefinition) -> None:
        self._registry.register(definition)

    def resolve_graph(self, workflow_id: str, workflow_version: str) -> Any:
        """Return the compiled graph for a transport adapter such as AG-UI.

        The adapter owns streaming/invocation in this integration mode; the
        platform still owns exact definition resolution and graph construction.
        Other callers should prefer start()/resume() so execution metadata and
        lifecycle handling remain centralized.
        """
        definition = self._registry.get(workflow_id, workflow_version)
        return self._graph_factory.get_graph(definition)

    def _resolve(self, context: WorkflowContext):
        return self._registry.get(context.workflow_id, context.workflow_version)

    @staticmethod
    def _config(context: WorkflowContext) -> dict[str, Any]:
        """Map platform context to LangGraph's thread and run metadata."""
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
        if context.thread_id in self._threads:
            raise WorkflowThreadConflictError(
                f"Thread '{context.thread_id}' is already known to this runtime; "
                "use resume() to continue it"
            )

        graph = self._graph_factory.get_graph(definition)
        self._threads[context.thread_id] = context
        # Retain the thread association even if invocation raises: the graph
        # may have checkpointed partial progress before the exception. A caller
        # must inspect/recover the thread rather than accidentally starting it
        # again with the same checkpoint identity.
        output = await graph.ainvoke(dict(input), config=self._config(context))
        status = "INTERRUPTED" if output and "__interrupt__" in output else "COMPLETED"
        return self._result(context, status, output)

    async def resume(
        self,
        context: WorkflowContext,
        input: Mapping[str, Any],
    ) -> WorkflowExecutionResult:
        definition = self._resolve(context)
        known_context = self._threads.get(context.thread_id)
        if known_context is None:
            raise WorkflowExecutionNotFoundError(
                f"Thread '{context.thread_id}' is not known to this runtime instance"
            )
        if (
            known_context.workflow_id != context.workflow_id
            or known_context.workflow_version != context.workflow_version
            or known_context.actor_id != context.actor_id
            or known_context.tenant_id != context.tenant_id
        ):
            raise WorkflowContextMismatchError(
                "A thread cannot be resumed with a different workflow, actor or tenant"
            )

        graph = self._graph_factory.get_graph(definition)
        # Record the latest execution attempt for status responses.
        self._threads[context.thread_id] = context
        output = await graph.ainvoke(
            Command(resume=dict(input)),
            config=self._config(context),
        )
        status = "INTERRUPTED" if output and "__interrupt__" in output else "COMPLETED"
        return self._result(context, status, output)

    async def get_status(self, thread_id: str) -> WorkflowExecutionResult:
        context = self._threads.get(thread_id)
        if context is None:
            raise WorkflowExecutionNotFoundError(
                f"Thread '{thread_id}' is not known to this runtime instance"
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
