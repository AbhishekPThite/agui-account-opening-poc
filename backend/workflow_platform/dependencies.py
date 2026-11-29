"""Explicit dependency bundle supplied when a workflow graph is built."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class WorkflowDependencies:
    """Infrastructure and integration dependencies for graph construction.

    Keep business-specific clients in the named services map rather than
    adding account-opening-specific fields to the platform contract.
    """

    checkpointer: Any | None = None
    services: Mapping[str, Any] = field(default_factory=dict)
