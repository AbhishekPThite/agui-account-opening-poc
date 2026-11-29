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

The existing AG-UI endpoint still invokes the compiled graph directly. Its transport lifecycle has not yet been connected to runtime `start()/resume()`, so the repository currently supports platform-runtime executions and is not yet end-to-end AG-UI session recovery.

## Tests

Run the complete regression suite from this directory:

```bash
python -m unittest discover -s tests -t . -v
```

Or, if pytest is installed:

```bash
pytest -q
```
