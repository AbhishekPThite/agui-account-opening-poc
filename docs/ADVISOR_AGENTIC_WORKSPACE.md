# Advisor Agentic Workspace

## Objective

Evolve the account-opening POC into an internal wealth-advisor workspace where the advisor states an outcome, the agent coordinates the work, deterministic services enforce business rules, and the advisor retains control over material decisions.

The first release is advisor-only. Client-facing experiences are explicitly out of scope.

## Experience model

The workspace has four integrated surfaces:

1. **Operational dashboard** — application context, completion, task status, blockers, exceptions and recent agent activity.
2. **Conversational copilot** — accepts objectives, questions and change requests; explains what the agent is doing and why.
3. **Agent orchestration** — plans work, coordinates existing workflow capabilities, respects dependencies and reports progress.
4. **Enterprise controls** — deterministic validation, approval gates, audit history and safe failure/retry behaviour.

The dashboard and conversation are complementary. The dashboard is the operational source of visibility; conversation is the primary command and explanation channel. Structured forms remain available for precise review and data capture.

## Architecture principles

- Preserve the existing LangGraph account-opening journey and regression suite.
- Evolve incrementally; do not rewrite the working workflow.
- Separate business process state, task execution state, agent reasoning state and UI presentation state.
- Keep authoritative business rules in deterministic domain services / enterprise APIs, not in LLM prompts.
- Use LangGraph for agent reasoning, coordination and resumable workflow execution.
- Do not introduce specialist agents until there is a concrete bounded capability and measurable benefit.
- Model dependencies explicitly; independent read or preparation tasks may run in parallel, dependent tasks must wait.
- Every task has an owner (agent, human or system), status, inputs/outputs, dependencies and execution history.
- Conversational prefill never submits a form, completes a mandatory stage or grants approval.
- Material actions remain subject to explicit human approval and server-side authorization.
- Preserve thread checkpointing, idempotency and auditability.
- No real account opening, production credentials or live customer data in this POC.

## Target logical architecture

```text
Advisor Workspace (Angular + AG-UI)
  |-- Operational dashboard
  |-- Conversational copilot
  |-- Task / activity / exception views
  |-- Existing dynamic forms and review widgets
             |
             v
Advisor Experience API / AG-UI adapter
             |
             v
LangGraph Advisor Orchestrator
  |-- Objective interpretation and planning
  |-- Task coordination and dependency handling
  |-- Existing account-opening workflow
  |-- Human intervention / approval
  |-- Progress and outcome projection
             |
       +-----+---------------------+
       |                           |
       v                           v
Deterministic domain services   Enterprise adapters
(validation / assessment)       (Java APIs, future Pega etc.)
       |                           |
       +-------------+-------------+
                     v
       Checkpoint, task history, audit and telemetry
```

This is a logical target, not a mandate to create all components immediately. Existing modules should be reused where their responsibilities already fit.

## Initial task model

The task registry will be introduced as a small typed application capability, not as a generic workflow platform.

A task should carry:

- `task_id`: stable identifier within a journey.
- `task_type`: bounded action such as profile retrieval or risk information capture.
- `title` and `description`: advisor-readable explanation.
- `owner`: `AGENT`, `ADVISOR` or `SYSTEM`.
- `status`: `PENDING`, `READY`, `IN_PROGRESS`, `WAITING_FOR_ADVISOR`, `BLOCKED`, `COMPLETED` or `FAILED`.
- `depends_on`: task identifiers that must complete first.
- `created_at`, `updated_at` and attempt / execution metadata.
- `result_summary` and `error_code` where applicable.

The task model must not duplicate the authoritative application data or replace LangGraph checkpoint state. It is a projection of work and its lifecycle for orchestration and advisor visibility.

## Human control model

- Information retrieval and non-mutating preparation may be automated within configured permissions.
- Data capture can be assisted by conversation, but required structured submissions remain explicit.
- Changes to application data are validated by deterministic services.
- Approval, rejection, submission to enterprise systems and other material actions require explicit authorization.
- The agent must distinguish completed work, proposed work, blocked work and work awaiting advisor input.

## Delivery plan

### M1 — Advisor workspace shell
- Establish the advisor-first application layout.
- Provide persistent conversation, operational overview and task/activity surfaces.
- Keep the existing account-opening widgets available.
- Do not change backend workflow semantics.

### M2 — Task registry and dependency model
- Define typed task contracts and lifecycle transitions.
- Derive initial tasks from existing application/journey state.
- Add focused unit tests.

### M3 — Objective-based planner
- Translate advisor objectives into a constrained plan using supported task types.
- Validate plans and dependencies before execution.
- No arbitrary tool execution or autonomous approval.

### M4 — Execution and progress reporting
- Coordinate existing workflow capabilities.
- Publish task lifecycle events and progress to the workspace.
- Handle retries and failures explicitly.

### M5 — Human intervention and approvals
- Surface advisor-owned tasks and approval requests.
- Preserve explicit approval interrupts and fresh-review requirements.

### M6 — Audit and observability
- Record task transitions, actor, action, outcome and correlation identifiers.
- Provide an advisor-readable activity history.

### M7 — End-to-end hardening
- Validate complete journeys, restart behaviour, failure recovery and CI.

## First milestone acceptance criteria

- Advisor workspace is the primary application shell.
- Advisor can initiate an account-opening objective from the workspace.
- Existing AG-UI conversation and dynamic widgets continue to work.
- Operational overview can show current application context and existing section status.
- Task/activity areas have honest empty or informational states until the task registry is implemented; no fabricated agent activity.
- Responsive layout works on desktop and narrower screens.
- Existing backend and frontend tests remain green; new UI behaviour receives tests.
