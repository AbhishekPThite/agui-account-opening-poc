"""Build and cache compiled workflow graphs by workflow ID and version."""
from __future__ import annotations

from typing import Any, Dict, Tuple

from workflow_platform.contracts import WorkflowDefinition
from workflow_platform.dependencies import WorkflowDependencies


class GraphBuildError(RuntimeError):
    """Raised when a workflow definition cannot produce an executable graph."""


class GraphFactory:
    """Construct each registered workflow/version graph once per process."""

    def __init__(self, dependencies: WorkflowDependencies | None = None) -> None:
        self._dependencies = dependencies or WorkflowDependencies()
        self._graphs: Dict[Tuple[str, str], Any] = {}

    def get_graph(self, definition: WorkflowDefinition) -> Any:
        key = (definition.workflow_id, definition.version)
        if key not in self._graphs:
            try:
                graph = definition.build(self._dependencies)
            except Exception as exc:
                raise GraphBuildError(
                    f"Could not build workflow '{key[0]}' version '{key[1]}'"
                ) from exc

            if graph is None or not callable(getattr(graph, "ainvoke", None)):
                raise GraphBuildError(
                    f"Workflow '{key[0]}' version '{key[1]}' did not return "
                    "an executable graph with ainvoke()"
                )
            self._graphs[key] = graph

        return self._graphs[key]

    def invalidate(self, workflow_id: str, version: str) -> bool:
        """Drop one cached graph, for controlled deployment/test lifecycle use."""
        return self._graphs.pop((workflow_id, version), None) is not None

    def clear(self) -> None:
        """Drop all compiled graph instances."""
        self._graphs.clear()
