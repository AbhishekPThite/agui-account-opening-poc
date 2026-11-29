import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from ag_ui_langgraph import LangGraphAgent, add_langgraph_fastapi_endpoint

logging.basicConfig(level=logging.INFO)

from infrastructure.checkpointer import (
    checkpointer_backend,
    close_checkpointer,
    setup_checkpointer,
)
from integrations.java.enterprise_api import JavaExperienceApi
from workflow.definition import AccountOpeningWorkflow
from workflow_platform.dependencies import WorkflowDependencies
from workflow_platform.graph_factory import GraphFactory
from workflow_platform.registry import WorkflowRegistry
from workflow_platform.runtime import LangGraphWorkflowRuntime


@asynccontextmanager
async def lifespan(app: FastAPI):
    saver = await setup_checkpointer()
    client_api = JavaExperienceApi()
    await client_api.start()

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
    )
    runtime.register(AccountOpeningWorkflow())

    # AG-UI currently owns streaming and invocation. Resolve the compiled graph
    # through the platform so registration and graph construction have one path.
    graph = runtime.resolve_graph("account-opening", "1.0.0")
    app.state.workflow_registry = registry
    app.state.workflow_runtime = runtime

    agui_agent = LangGraphAgent(
        name="account-opening-agent",
        graph=graph,
        description="Wealth account opening assistant",
        emit_raw_events=False,
        emit_interrupt_outcome=True,
    )
    add_langgraph_fastapi_endpoint(app, agui_agent, path="/agent")
    try:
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
    }
