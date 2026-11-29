import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from ag_ui_langgraph import LangGraphAgent

logging.basicConfig(level=logging.INFO)

from infrastructure.checkpointer import (
    checkpointer_backend,
    close_checkpointer,
    get_checkpointer_pool,
    setup_checkpointer,
)
from infrastructure.execution_context_repository import (
    PostgresExecutionContextRepository,
)
from integrations.java.enterprise_api import JavaExperienceApi
from presentation.agui_lifecycle import add_platform_agui_endpoint
from workflow.definition import AccountOpeningWorkflow
from workflow_platform.dependencies import WorkflowDependencies
from workflow_platform.execution_context import InMemoryExecutionContextRepository
from workflow_platform.graph_factory import GraphFactory
from workflow_platform.registry import WorkflowRegistry
from workflow_platform.runtime import LangGraphWorkflowRuntime


@asynccontextmanager
async def lifespan(app: FastAPI):
    saver = await setup_checkpointer()
    client_api = JavaExperienceApi()
    try:
        await client_api.start()

        if checkpointer_backend() == "postgres":
            execution_context_repository = PostgresExecutionContextRepository(
                get_checkpointer_pool()
            )
            await execution_context_repository.initialize()
        else:
            # Explicitly non-durable development mode; production recovery requires PostgreSQL.
            execution_context_repository = InMemoryExecutionContextRepository()

        dependencies = WorkflowDependencies(
            checkpointer=saver,
            services={
                "client_api": client_api,
                "draft_api": client_api,
            },
        )
        registry = WorkflowRegistry()
        runtime = LangGraphWorkflowRuntime(
            registry=registry,
            graph_factory=GraphFactory(dependencies),
            execution_context_repository=execution_context_repository,
        )
        runtime.register(AccountOpeningWorkflow())

        # AG-UI currently owns streaming/invocation. Resolve the graph through
        # the platform; transport lifecycle integration will persist AG-UI thread context.
        graph = runtime.resolve_graph("account-opening", "1.0.0")
        app.state.workflow_registry = registry
        app.state.workflow_runtime = runtime
        app.state.execution_context_repository = execution_context_repository

        agui_agent = LangGraphAgent(
            name="account-opening-agent",
            graph=graph,
            description="Wealth account opening assistant",
            emit_raw_events=False,
            emit_interrupt_outcome=True,
        )
        add_platform_agui_endpoint(
            app,
            agui_agent,
            execution_context_repository,
            workflow_id="account-opening",
            workflow_version="1.0.0",
            path="/agent",
        )
        yield
    finally:
        await client_api.close()
        await close_checkpointer()


app = FastAPI(
    title="Wealth Account Opening AG-UI POC",
    version="0.5.0",
    lifespan=lifespan,
)

# Local development only. Restrict origins to your actual Angular host in shared environments.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_credentials=True,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "account-opening-agent",
        "checkpointer": checkpointer_backend(),
        "execution_context_store": (
            "postgres" if checkpointer_backend() == "postgres" else "memory"
        ),
    }
