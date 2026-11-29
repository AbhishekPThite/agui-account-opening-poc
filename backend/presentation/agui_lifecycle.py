"""AG-UI transport adapter that persists platform execution context.

The AG-UI protocol owns streaming and interrupt/resume semantics. This adapter
adds trusted execution identity and durable thread metadata before delegating
the run to LangGraphAgent.
"""
from __future__ import annotations

import os
import uuid
from typing import Any

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from ag_ui_langgraph import LangGraphAgent
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

from workflow_platform.contracts import WorkflowContext
from workflow_platform.execution_context import ExecutionContextRepository


class AguiExecutionContextConflict(RuntimeError):
    """Raised when an AG-UI thread is already owned by another execution."""


def _identity_value(principal: Any, name: str) -> str | None:
    if isinstance(principal, dict):
        value = principal.get(name)
    else:
        value = getattr(principal, name, None)
    return value if isinstance(value, str) and value.strip() else None


def resolve_trusted_identity(request: Request) -> tuple[str, str]:
    """Resolve actor and tenant from trusted backend context, never request JSON.

    Authentication middleware should set request.state.principal with
    actor_id and tenant_id. For local POC work only, an explicit environment
    opt-in can provide a fixed development identity.
    """
    principal = getattr(request.state, "principal", None)
    actor_id = _identity_value(principal, "actor_id")
    tenant_id = _identity_value(principal, "tenant_id")

    # Also support explicit values populated by an upstream auth dependency.
    actor_id = actor_id or _identity_value(request.state, "actor_id")
    tenant_id = tenant_id or _identity_value(request.state, "tenant_id")

    if actor_id and tenant_id:
        return actor_id, tenant_id

    dev_identity_enabled = os.getenv(
        "AGUI_DEV_IDENTITY_ENABLED", "false"
    ).strip().lower() == "true"
    if dev_identity_enabled:
        dev_actor_id = os.getenv("AGUI_DEV_ACTOR_ID", "local-advisor").strip()
        dev_tenant_id = os.getenv("AGUI_DEV_TENANT_ID", "wealth-demo").strip()
        if dev_actor_id and dev_tenant_id:
            return dev_actor_id, dev_tenant_id

    raise HTTPException(
        status_code=401,
        detail="Authenticated actor and tenant context are required",
    )


async def persist_agui_execution_context(
    repository: ExecutionContextRepository,
    *,
    workflow_id: str,
    workflow_version: str,
    thread_id: str,
    run_id: str,
    actor_id: str,
    tenant_id: str,
    correlation_id: str,
) -> WorkflowContext:
    """Create or update the durable association for an AG-UI thread."""
    context = WorkflowContext(
        workflow_id=workflow_id,
        workflow_version=workflow_version,
        thread_id=thread_id,
        run_id=run_id,
        actor_id=actor_id,
        tenant_id=tenant_id,
        correlation_id=correlation_id,
    )

    persisted = await repository.get(thread_id)
    if persisted is None:
        if await repository.create(context):
            return context
        # Another request may have reserved the same thread concurrently.
        persisted = await repository.get(thread_id)
        if persisted is None:
            raise AguiExecutionContextConflict(
                "The AG-UI thread could not be reserved; retry the request"
            )

    if (
        persisted.workflow_id != workflow_id
        or persisted.workflow_version != workflow_version
        or persisted.actor_id != actor_id
        or persisted.tenant_id != tenant_id
    ):
        raise AguiExecutionContextConflict(
            "The AG-UI thread belongs to a different workflow, version, actor or tenant"
        )

    if not await repository.update(context):
        raise AguiExecutionContextConflict(
            "The AG-UI thread context changed while the request was being registered"
        )
    return context


def add_platform_agui_endpoint(
    app: FastAPI,
    agent: LangGraphAgent,
    repository: ExecutionContextRepository,
    *,
    workflow_id: str,
    workflow_version: str,
    path: str = "/agent",
) -> None:
    """Mount AG-UI while registering trusted, durable platform thread metadata.

    A fresh LangGraphAgent is created for each request so run-specific metadata
    is isolated and the library's active-run state is never shared.
    """

    @app.post(path)
    async def platform_agui_endpoint(
        input_data: RunAgentInput,
        request: Request,
    ):
        if not input_data.run_id:
            raise HTTPException(
                status_code=422,
                detail="AG-UI run_id is required",
            )

        # Match LangGraphAgent's native behaviour: generate a thread ID when
        # the client omits one, then persist and stream using that same ID.
        if not input_data.thread_id:
            input_data = input_data.model_copy(
                update={"thread_id": str(uuid.uuid4())}
            )

        actor_id, tenant_id = resolve_trusted_identity(request)
        correlation_id = (
            request.headers.get("x-correlation-id") or str(uuid.uuid4())
        )

        try:
            context = await persist_agui_execution_context(
                repository,
                workflow_id=workflow_id,
                workflow_version=workflow_version,
                thread_id=input_data.thread_id,
                run_id=input_data.run_id,
                actor_id=actor_id,
                tenant_id=tenant_id,
                correlation_id=correlation_id,
            )
        except AguiExecutionContextConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        # LangGraphAgent merges this base config with the AG-UI thread config.
        # The client-provided run_id remains the AG-UI protocol run identifier;
        # it is distinct from LangGraph's internal chain run IDs.
        run_config = dict(agent.config or {})
        metadata = dict(run_config.get("metadata") or {})
        metadata.update(
            {
                "workflow_id": context.workflow_id,
                "workflow_version": context.workflow_version,
                "thread_id": context.thread_id,
                "run_id": context.run_id,
                "actor_id": context.actor_id,
                "tenant_id": context.tenant_id,
                "correlation_id": context.correlation_id,
            }
        )
        run_config["metadata"] = metadata

        request_agent = LangGraphAgent(
            name=agent.name,
            graph=agent.graph,
            description=agent.description,
            config=run_config,
            emit_interrupt_outcome=agent.emit_interrupt_outcome,
            emit_raw_events=agent.emit_raw_events,
        )
        encoder = EventEncoder(accept=request.headers.get("accept"))

        async def event_generator():
            async for event in request_agent.run(input_data):
                yield encoder.encode(event)

        return StreamingResponse(
            event_generator(),
            media_type=encoder.get_content_type(),
        )

    @app.get(f"{path.rstrip('/')}/health")
    def platform_agui_health():
        return {
            "status": "ok",
            "agent": {"name": agent.name},
            "workflow": {
                "id": workflow_id,
                "version": workflow_version,
            },
        }
