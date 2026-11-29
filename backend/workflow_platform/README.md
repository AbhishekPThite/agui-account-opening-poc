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

## Workflow registry

`WorkflowRegistry` stores definitions under the exact pair
`(workflow_id, version)`.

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

The runtime implementation is split into three pieces:

- `WorkflowDependencies`: explicit infrastructure and integration dependency bundle.
- `GraphFactory`: builds and caches compiled graphs by exact workflow ID/version.
- `LangGraphWorkflowRuntime`: resolves definitions, invokes graphs, resumes
  using LangGraph `Command(resume=...)`, and reads checkpoint snapshots.

### LangGraph configuration mapping

The runtime maps `WorkflowContext.thread_id` to
`configurable.thread_id`. Workflow ID/version, run ID, actor, tenant and
correlation identifiers are attached as run metadata. Actor and tenant values
must be sourced from trusted server-side identity in shared environments.

### Current limitations

- The graph cache and thread-to-context index are process-local.
- `get_status(thread_id)` works for threads observed by this runtime instance.
  Cross-process status lookup requires a durable execution-context repository;
  it is intentionally not simulated by an in-memory map.
- The runtime does not translate LangGraph events into AG-UI events. The
  existing AG-UI integration remains unchanged.
- The runtime does not infer workflow business state or approval policy.

- `resume()` requires the thread to have been observed by the same runtime
  instance and verifies the workflow ID/version, actor and tenant association.
  It does not accept a browser-supplied identity as proof of authorization.
- If an invocation raises after potentially checkpointing progress, the
  runtime retains the thread association and prevents a second `start()` on
  that thread. The caller must inspect/recover it rather than blindly replay.
- Because the thread index is in memory, resuming after process restart is not
  supported yet. A durable execution-context repository is a later hardening
  increment, before multi-process production deployment.

The first tests use a fake graph to verify orchestration contracts without
changing or requiring the Account Opening graph. Wiring Account Opening as a
registered definition is a separate integration increment.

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

`resolve_graph()` is a deliberate bridge for transports that currently need
the compiled LangGraph object. New channel integrations should prefer the
runtime's `start()` and `resume()` methods when they own invocation.
