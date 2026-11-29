# Workflow Platform Contracts

This package contains cross-workflow contracts only. It must not contain
Account Opening business state, nodes, validation rules or routing.

## v1 contracts

- `WorkflowContext`: immutable metadata for a workflow thread and execution.
- `WorkflowDefinition`: structural interface implemented by each business workflow.
- `WorkflowExecutionResult`: normalized result returned by the runtime.
- `WorkflowRuntime`: channel-neutral start, resume and status interface.

The contracts intentionally do not import LangGraph, FastAPI or AG-UI. The
first runtime adapter will use LangGraph, while transport-specific event
translation remains outside these contracts.

## Trust boundary

`actor_id` and `tenant_id` are expected to come from trusted server-side
authentication/authorization context in shared environments. They must not be
accepted as authoritative merely because a browser supplied them.

## Current scope

This increment defines interfaces only. It does not replace the existing
Account Opening graph, checkpointer, FastAPI endpoint or AG-UI event stream.
