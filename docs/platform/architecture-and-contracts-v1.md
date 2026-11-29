# Agentic Workflow Platform — Architecture & Contracts v1

**Status:** Proposed — Milestone 1  
**Target maturity:** Level 2 — Reusable Agentic Workflow Platform  
**Reference implementation:** Account Opening  
**Branch:** `feature/agentic-workflow-platform-level-2`

## 1. Purpose

Extract reusable workflow execution capabilities from the Account Opening POC so that another business workflow can use the same runtime, conversation lifecycle, persistence, human-interaction and UI/event infrastructure without copying Account Opening code.

### Guiding principle

> The platform owns how a workflow runs. A workflow owns what the workflow does.

The platform is not a universal business workflow. It is a reusable execution and interaction foundation for independently defined workflows.

## 2. Architectural boundaries

### Platform responsibilities

- Workflow registration and version selection.
- Workflow invocation and execution lifecycle.
- Common execution context and correlation identifiers.
- Checkpoint persistence and recovery integration.
- Conversation/thread lifecycle integration.
- Human interrupt, approval-input and resume mechanics.
- Workflow event envelope and event delivery adapters.
- UI metadata contracts and frontend rendering capabilities.
- Provider-neutral interfaces for model and tool integrations.
- Common technical telemetry and audit extension points.

### Workflow responsibilities

- Business graph topology, nodes and conditional routing.
- Workflow-specific typed state and state transitions.
- Business validation, eligibility and decision rules.
- Workflow prompts, extraction schemas and domain context.
- Business API orchestration and domain-specific side effects.
- UI metadata values, forms, summaries and business actions.
- Approval policy: who may approve, what is approved and under which conditions.

### Enterprise service responsibilities

- Identity, authentication, authorization and entitlements.
- Authoritative customer, account and application records.
- Enterprise API gateway and downstream systems.
- Secret management, network policy and infrastructure.
- Enterprise audit retention and security monitoring.

The platform may integrate with enterprise controls, but must not replace them.

## 3. Logical architecture

```text
Experience / Channel
  Angular host | Conversation UI | AG-UI adapter
                 |
                 v
Platform capabilities
  Workflow Registry + Runtime
  Conversation Lifecycle
  State / Checkpoint Adapter
  Human Interaction
  Event Contract + Delivery
  UI Metadata Contract
  AI Provider / Tool Interfaces
  Telemetry / Audit Hooks
                 |
                 v
Workflow definitions
  Account Opening | KYC Remediation | Lending
  Each owns its graph, typed state and business rules
                 |
                 v
Enterprise services
  Identity | Client APIs | Product APIs | Databases
  API Gateway | Monitoring | Secret Management
```

This is a logical boundary, not a mandate to deploy each capability as a separate service. The initial implementation remains a modular monolith.

## 4. Core contracts

The following are proposed Python-facing interfaces. They are design contracts for v1, not existing repository classes. Exact module paths and implementation details will be decided during the implementation increments.

### 4.1 Workflow identity

A workflow is identified by a stable identifier and an explicit version.

- `workflow_id`: stable business workflow key, e.g. `account-opening`.
- `version`: immutable workflow definition version, e.g. `1.0.0`.
- A running thread must remain associated with the workflow version that created it.
- A deployment must not silently resume a checkpoint with an incompatible state schema.

### 4.2 Workflow execution context

The platform supplies common execution metadata separately from workflow business state.

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class WorkflowContext:
    workflow_id: str
    workflow_version: str
    thread_id: str
    run_id: str
    actor_id: str
    tenant_id: str
    correlation_id: str
```

Rules:

- The context is platform metadata; it is not a substitute for authenticated identity.
- `actor_id` and `tenant_id` must be populated from a trusted authentication boundary in shared environments, never trusted solely from browser input.
- `thread_id` identifies a durable workflow conversation/checkpoint stream.
- `run_id` identifies one execution attempt.
- `correlation_id` connects logs, traces and downstream calls.

### 4.3 Workflow definition

Each workflow supplies its own typed state schema and graph builder.

```python
from typing import Protocol, Any

class WorkflowDefinition(Protocol):
    workflow_id: str
    version: str
    state_schema: type

    def build(self, dependencies: Any) -> Any:
        """Build and return the compiled workflow graph."""
        ...
```

Contract rules:

- The platform does not own or interpret business-specific state fields.
- The graph builder receives explicit dependencies; avoid hidden global clients.
- The platform validates registration metadata and prevents duplicate registration of the same workflow/version.
- LangGraph is the initial graph engine. The platform runtime may use LangGraph internally without forcing every channel or application to depend directly on LangGraph types.

### 4.4 Runtime

```python
class WorkflowRuntime(Protocol):
    def register(self, definition: WorkflowDefinition) -> None: ...

    async def start(
        self,
        workflow_id: str,
        context: WorkflowContext,
        input: dict[str, object],
    ) -> object: ...

    async def resume(
        self,
        context: WorkflowContext,
        input: dict[str, object],
    ) -> object: ...

    async def get_status(self, thread_id: str) -> object: ...
```

The runtime is responsible for:

- Resolving a registered workflow and version.
- Creating or continuing an execution using the supplied context.
- Invoking the graph through the graph-engine adapter.
- Applying persistence and event-delivery integrations.
- Returning a normalized execution result or raising a typed platform error.

The runtime does not decide business routing or mutate domain state itself.

### 4.5 State and checkpoint persistence

The v1 platform defines an adapter boundary around checkpoint storage. LangGraph's checkpointer remains the initial implementation.

Conceptual responsibilities:

- Save execution state and interrupt/checkpoint metadata.
- Load the latest checkpoint for a thread.
- Associate checkpoint data with workflow identity and version.
- Fail safely when the workflow version or state schema is incompatible.
- Support memory persistence for local tests and PostgreSQL for durable POC use.

Important distinction:

- A checkpoint is execution recovery state.
- It is not the authoritative business application record.
- Business records and approval evidence remain in the appropriate enterprise systems.

### 4.6 Workflow event envelope

All channels should consume a stable platform event envelope. Transport-specific events such as AG-UI are produced by adapters.

Conceptual envelope:

```json
{
  "event_id": "unique-event-id",
  "event_type": "WORKFLOW_STATE_UPDATED",
  "workflow_id": "account-opening",
  "workflow_version": "1.0.0",
  "thread_id": "thread-id",
  "run_id": "run-id",
  "correlation_id": "correlation-id",
  "sequence": 12,
  "occurred_at": "ISO-8601 timestamp",
  "payload": {}
}
```

Initial event types:

- `WORKFLOW_STARTED`
- `WORKFLOW_STATE_UPDATED`
- `USER_INPUT_REQUIRED`
- `APPROVAL_REQUIRED`
- `WORKFLOW_RESUMED`
- `WORKFLOW_COMPLETED`
- `WORKFLOW_FAILED`

Rules:

- Events describe what happened; they are not commands to execute business actions.
- Event payloads must not expose secrets or unnecessary sensitive customer data.
- Sequence/order semantics must be defined by the event publisher for a thread.
- AG-UI mapping belongs in an adapter, not inside business nodes.
- A UI widget identifier is presentation metadata, not a workflow routing instruction.

### 4.7 Human interaction

The platform provides generic pause/resume mechanics. Workflow policy remains in the workflow and enterprise authorization layer.

Conceptual interaction request:

```python
@dataclass
class HumanInteractionRequest:
    interaction_id: str
    interaction_type: str  # INPUT_REQUIRED | APPROVAL_REQUIRED
    prompt: str
    response_schema: dict[str, object]
    expires_at: str | None = None
```

Rules:

- The workflow explicitly decides when an interaction is required.
- The platform persists enough execution state to resume the same thread.
- A response is validated against its declared schema before being passed to the workflow.
- The platform does not infer approval from conversational text.
- Approval authorization must be checked using trusted identity, entitlements and server-side policy.
- An approval should be bound to the relevant business object and review version/hash where applicable.

### 4.8 UI metadata

The platform defines a common rendering contract, while each workflow supplies its own business-specific content.

A UI projection may include:

- `mode`: FORM, SUMMARY, DASHBOARD, ALERT or other registered presentation mode.
- `widgetId`: key resolved through an allow-listed widget registry.
- `title` and `description`.
- `fields`: typed field definitions and constraints.
- `data`: workflow-provided display data.
- `actions`: declared actions with stable action identifiers.
- `journeyStatus`: optional workflow-provided progress projection.

Rules:

- UI metadata is declarative; it is not executable code.
- Frontend components are resolved through an allow-listed registry.
- The backend remains authoritative for validation and state transitions.
- The frontend must not mark a business step complete merely because a widget was displayed or a button was clicked.
- Workflow-specific fields and section names remain owned by the workflow.

### 4.9 AI and integration interfaces

The platform may expose provider-neutral interfaces for model invocation, structured extraction and tool execution.

The workflow supplies the task, domain instructions and schema. The platform supplies provider integration, request lifecycle, tracing and common error handling.

Rules:

- Model output is untrusted input and must be validated.
- AI output cannot grant permissions, approve transactions or bypass business validation.
- Tool execution must use explicit allow-listed tools and trusted authorization context.
- Workflow business logic must not depend on a specific model vendor's response format.

## 5. Execution lifecycle

```text
Register workflow definition
          |
Start workflow with trusted context
          |
Resolve workflow ID + version
          |
Load/create checkpoint for thread
          |
Invoke workflow graph
          |
   +------+-------------------+
   |                          |
Workflow continues       Human input required
   |                          |
Publish normalized event  Persist interrupt/checkpoint
   |                          |
Complete / fail            Deliver interaction request
                              |
                         Receive response
                              |
                       Validate / authorize
                              |
                         Resume same thread
                              |
                       Continue workflow graph
```

The platform handles lifecycle and infrastructure concerns. The workflow graph determines the business path.

## 6. Error model

The platform should normalize technical failures without masking their causes.

Initial categories:

- `WorkflowNotFound`
- `WorkflowVersionNotFound`
- `WorkflowAlreadyRegistered`
- `InvalidWorkflowInput`
- `CheckpointNotFound`
- `CheckpointIncompatible`
- `InvalidInteractionResponse`
- `InteractionNotPending`
- `WorkflowExecutionFailed`
- `IntegrationUnavailable`

Business validation failures remain workflow/domain errors and should be represented as actionable workflow outcomes where appropriate, not indiscriminately converted into platform failures.

## 7. Explicit non-goals for v1

- Replacing LangGraph or building a new graph engine.
- Splitting platform capabilities into microservices.
- Building a universal business state schema.
- Replacing enterprise identity, authorization, audit or system-of-record services.
- Building a general-purpose autonomous agent that can call arbitrary tools.
- Moving Account Opening business rules into the platform.
- Replacing AG-UI; AG-UI remains one supported event/channel adapter.
- Designing production multi-region active-active execution in this milestone.

## 8. Mapping from the current POC

| Current component | Target ownership | v1 treatment |
|---|---|---|
| `backend/main.py` | Application composition root | Eventually wires runtime, registry and adapters |
| `backend/workflow/graph.py` | Account Opening workflow | Keep graph topology and business routing here |
| `backend/workflow/nodes.py` | Account Opening workflow | Keep business nodes here |
| `backend/workflow/state.py` | Account Opening workflow | Keep typed business state here |
| `backend/infrastructure/checkpointer.py` | Platform persistence adapter | Extract behind checkpoint boundary |
| `backend/integrations/llm/model_client.py` | AI provider integration | Evolve toward provider interface |
| `backend/integrations/java/enterprise_api.py` | Enterprise integration | Keep API adapter outside workflow core |
| Frontend AG-UI event processor | Channel/event adapter | Map transport events to platform UI state |
| Frontend journey state service | Experience state | Keep presentation state separate from backend state |
| Frontend widget renderer/registry | UI engine | Reuse allow-listed rendering capability |

Do not move code solely to match folder names. Move it when the ownership boundary and contract are clear.

## 9. Acceptance criteria for Milestone 1

Milestone 1 is complete when:

1. Platform and workflow responsibilities are agreed and documented.
2. Workflow identity and versioning rules are defined.
3. Common execution context is separated conceptually from business state.
4. Workflow definition and runtime contracts are documented.
5. Checkpoint, event, human-interaction and UI metadata contracts are documented.
6. Security and authorization boundaries are explicit.
7. The contracts can support Account Opening and a second workflow without adding Account Opening-specific fields to platform core.

## 10. Next implementation increments

1. Add platform package skeleton and minimal contract types.
2. Implement workflow registration and a LangGraph-backed runtime adapter.
3. Add checkpoint and event adapter interfaces around existing infrastructure.
4. Adapt Account Opening to register as the first workflow without changing its business graph.
5. Add contract and runtime tests before starting the second workflow.

**Architecture decision:** begin as a modular monolith in this repository. Extract services or separate packages only when deployment, scaling, security ownership or independent release requirements justify that boundary.
