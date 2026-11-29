# Workflow Platform Contracts

This package contains cross-workflow contracts only. It must not contain
Account Opening business state, nodes, validation rules or routing.

## Core contracts

- `WorkflowContext`: immutable metadata for a workflow thread and execution.
- `WorkflowDefinition`: structural interface implemented by each business workflow.
- `WorkflowExecutionResult`: normalized result returned by the runtime.
- `WorkflowRuntime`: channel-neutral start, resume and status interface.
- `ExecutionContextRepository`: async persistence contract for thread ownership
  and latest execution metadata.

The contracts intentionally do not import LangGraph, FastAPI or AG-UI. The
first runtime adapter uses LangGraph, while transport-specific event
translation remains outside these contracts.

## Workflow registry

`WorkflowRegistry` stores definitions under the exact pair
(`workflow_id`, `version`).

- Duplicate registration of the same pair raises `DuplicateWorkflowError`.
- Different versions of the same workflow may coexist.
- `get(workflow_id, version)` requires an exact version and raises
  `WorkflowNotFoundError` rather than selecting a fallback.
- The registry stores definitions, not compiled graphs. The runtime is
  responsible for building/caching graphs with its dependency set.

This is an in-memory registry for the modular-monolith POC. A persistent or
distributed registry is not required until workflow deployment and
multi-process lifecycle requirements justify it.

## LangGraph runtime adapter

The runtime implementation is split into:

- `WorkflowDependencies`: explicit infrastructure and integration dependency bundle.
- `GraphFactory`: builds and caches compiled graphs by exact workflow ID/version.
- `LangGraphWorkflowRuntime`: resolves definitions, invokes graphs, resumes
  using LangGraph `Command(resume=...)`, and reads checkpoint snapshots.

The runtime maps `WorkflowContext.thread_id` to
`configurable.thread_id`. Workflow ID/version, run ID, actor, tenant and
correlation identifiers are attached as LangGraph run metadata. Actor and
tenant values must be sourced from trusted server-side identity in shared
environments.

## Execution context persistence

LangGraph's checkpointer and the platform execution-context repository have
separate responsibilities:

- LangGraph checkpoint storage persists graph state and pending interrupts.
- The execution-context repository persists the workflow ID/version, thread
  ID, latest run ID, actor, tenant and correlation ID needed to locate and
 authorize that checkpoint.

The repository contract supports atomic thread creation, lookup by thread ID
and guarded updates of run metadata. Workflow ID, version, actor and tenant
are immutable for a thread. A duplicate thread creation is rejected, including
when another runtime instance already created it.

Adapters:

- `InMemoryExecutionContextRepository`: tests and local development only;
  it is process-local and is not restart durable.
- `PostgresExecutionContextRepository`: durable adapter using the same
  psycopg async pool as the LangGraph PostgreSQL checkpointer. It creates the
  `workflow_execution_contexts` table if absent.

Configure `CHECKPOINTER_BACKEND=postgres` and `DATABASE_URL` to enable both
PostgreSQL checkpoint storage and durable execution metadata. With the
`memory` backend, both stores are intentionally non-durable. The health
endpoint reports the selected execution-context store.

### Recovery and authorization behaviour

- `start()` reserves a thread in the repository before graph invocation.
  If invocation fails after a possible checkpoint write, the reservation is
  retained so the same thread cannot be blindly started again.
- `resume()` reloads context from the repository, resolves the exact workflow
  version, verifies workflow/actor/tenant ownership, updates the latest run
  metadata and then resumes the LangGraph checkpoint.
- `get_status(thread_id, actor_id, tenant_id)` reloads context from the repository,
  verifies the caller's trusted actor and tenant identity, and reads the checkpoint,
  so a new runtime instance can inspect an authorized thread when both stores are durable.
- A thread cannot be resumed using a different workflow ID, version, actor or
  tenant. The browser must not be treated as the source of trusted identity.

### AG-UI lifecycle integration

The Account Opening application mounts AG-UI through
`presentation.agui_lifecycle.add_platform_agui_endpoint()`. This adapter:

- Keeps `LangGraphAgent` responsible for AG-UI event translation, streaming,
  and LangGraph interrupt/resume semantics.
- Registers the AG-UI `thread_id` and protocol `run_id` in the execution-context
  repository before starting the stream.
- Resolves `actor_id` and `tenant_id` from trusted backend request context.
  It never accepts these security identities from AG-UI request JSON or
  `forwardedProps`.
- Rejects reuse of a thread by a different actor, tenant, workflow or version.
- Updates the latest run and correlation identifiers for subsequent turns.
- Injects workflow and identity metadata into the per-request LangGraph run
  configuration, while creating a fresh agent instance for request isolation.

For local POC use only, a fixed development identity can be enabled explicitly
with `AGUI_DEV_IDENTITY_ENABLED=true`, `AGUI_DEV_ACTOR_ID` and
`AGUI_DEV_TENANT_ID`. Do not enable this fallback in shared or production
environments. Production deployments must populate `request.state.principal`
(or `request.state.actor_id` and `request.state.tenant_id`) from verified
authentication middleware.

This persists AG-UI thread ownership and run metadata, and the LangGraph
PostgreSQL checkpointer continues to persist graph state and interrupts. The
adapter deliberately leaves actual graph invocation and HITL continuation
inside `LangGraphAgent`; it does not yet route AG-UI calls through the
platform runtime's `start()/resume()` methods. A later increment can unify
that execution path without replacing the AG-UI transport contract.

## Account Opening registration

`workflow.definition.AccountOpeningWorkflow` is the first business workflow
registered with the platform. It declares:

- `workflow_id = "account-opening"`
- `version = "1.0.0"`
- `state_schema = AccountOpeningState`

Its `build()` delegates to the existing `workflow.graph.build_graph()` and
maps the generic `WorkflowDependencies` bundle to the existing checkpointer,
client API and draft API arguments. No Account Opening nodes, state fields or
routing rules have moved into the platform package.

During application startup, `main.py` registers this definition and resolves
the compiled graph through `LangGraphWorkflowRuntime.resolve_graph()`. The
compiled graph is still passed to `LangGraphAgent`, preserving the current
AG-UI streaming and interrupt behaviour.
