# Backend layout

- `main.py`: FastAPI application and AG-UI endpoint lifecycle.
- `workflow/`: Account Opening state, nodes, graph topology and `AccountOpeningWorkflow` platform definition.
- `workflow_platform/`: reusable workflow contracts, registry, runtime, graph factory and execution-context repository contract.
- `application/`: request extraction/classification, workflow actions and state-update projection.
- `domain/`: deterministic validation, application assessment and product requirements.
- `presentation/`: projection of domain/workflow state into the Angular widget contract.
- `integrations/llm/`: model client and extraction/assessment prompts.
- `integrations/java/`: Java Experience API adapter.
- `infrastructure/`: LangGraph checkpointer and PostgreSQL execution-context persistence adapters.
- `tests/unit/`, `tests/workflow/`: regression tests by responsibility.

There are no root-level compatibility shims: application code and tests import modules from their owning packages. Use package-qualified imports (for example, `from integrations.llm.model_client import ...` from `main.py`, or relative imports inside packages).

## Persistence configuration

The LangGraph checkpointer stores graph state. The platform execution-context repository stores thread ownership and workflow-version metadata.

- `CHECKPOINTER_BACKEND=memory` uses in-memory checkpoint and execution-context stores. This is suitable for local development only; process restart loses both.
- `CHECKPOINTER_BACKEND=postgres` with `DATABASE_URL` enables the PostgreSQL LangGraph checkpointer and the durable `workflow_execution_contexts` metadata table. Both share the same async connection pool.

The AG-UI endpoint is mounted through `presentation/agui_lifecycle.py`. It persists each AG-UI thread's workflow/version, trusted actor/tenant ownership, latest protocol run ID and correlation ID before streaming. Graph state and interrupts remain in the LangGraph checkpointer, and `LangGraphAgent` continues to own AG-UI streaming and resume semantics. This adapter does not yet route graph execution through the platform runtime's `start()/resume()` methods.

The adapter requires trusted identity on `request.state.principal` (with `actor_id` and `tenant_id`) or explicit `request.state.actor_id` / `request.state.tenant_id` values populated by authentication middleware. For local POC only, set `AGUI_DEV_IDENTITY_ENABLED=true` and optionally `AGUI_DEV_ACTOR_ID` / `AGUI_DEV_TENANT_ID`. Never enable the development fallback in shared or production environments.

## Tests

Run the complete regression suite from this directory:

```bash
python -m unittest discover -s tests -t . -v
```

Or, if pytest is installed:

```bash
pytest -q
```
