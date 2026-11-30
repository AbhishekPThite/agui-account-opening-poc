# Wealth Account Opening Copilot

## Current objective

Evolve the existing account-opening POC into an objective-driven copilot for internal wealth advisors.

The advisor describes the outcome they want. The agent coordinates the existing account-opening workflow, exposes progress, identifies missing information and prepares the application for review. The advisor remains responsible for required data confirmation and material decisions.

This iteration is deliberately limited to the **Wealth Account Opening Copilot**. A general advisor dashboard, relationship management, broad operational navigation and client-facing experience are out of scope.

## Target advisor experience

The interface uses a persistent two-panel layout:

- **Left panel — Copilot chat:** conversation history, advisor objectives and follow-up messages, streamed agent responses, and the next recommended action.
- **Right panel — Application workspace:** persistent client/account summary, journey completion and section statuses, manual section navigation, and the selected structured form or review widget.

The advisor can switch between conversational and manual interaction without losing the chat or application context.

The experience supports:

1. **Advisor objective** — a natural-language request describing the desired account and outcome.
2. **Conversation history** — advisor prompts and streamed agent responses remain visible throughout the journey.
3. **Next recommended action** — the copilot highlights the next outstanding workflow step.
4. **Application overview** — client identity and account configuration remain visible.
5. **Journey progress and manual navigation** — the advisor can open a section directly and use its structured form.
6. **Application review** — the existing summary and explicit review/approval flow remains in place.

The execution plan is derived from authoritative workflow state. It is not a static list of generated messages and is not yet a separate persistent task registry.

## Architecture principles

- Preserve the existing LangGraph account-opening journey and regression suite.
- Evolve incrementally; do not rewrite the working workflow.
- Keep LangGraph responsible for workflow coordination, resumability and advisor interaction.
- Keep authoritative business rules in deterministic domain services and enterprise APIs, not in LLM prompts.
- Conversational prefill never submits a form, completes a mandatory stage or grants approval.
- Required joint-owner and risk information must be explicitly submitted through the relevant structured form before the workflow marks those steps complete.
- Existing AG-UI streaming, PostgreSQL checkpointing, dynamic forms and approval interrupts remain intact.
- No real account opening, production credentials or live customer data in this POC.

## Current implementation shape

```text
Advisor objective
      |
      v
Angular Wealth Account Opening Copilot
  |-- LEFT: persistent conversation history
  |-- LEFT: next recommended action
  |-- RIGHT: application summary and progress
  |-- RIGHT: manual section navigation
  |-- RIGHT: existing structured form renderer
      |
      v
AG-UI / FastAPI
      |
      v
LangGraph account-opening workflow
  |-- Interpret objective and extract stated facts
  |-- Retrieve existing client profile
  |-- Assess profile completeness
  |-- Prepare joint-owner / risk / feature steps
  |-- Pause for advisor input and approval
      |
      +---- Deterministic domain validation
      |
      +---- Client and draft API adapters
      |
      v
PostgreSQL checkpointing
```

The current execution plan is a presentation projection of existing LangGraph state. It must not be treated as an independent source of truth or as a generic workflow engine.

## Execution plan contract

Each advisor-visible task has a stable identifier, title, status, description and optional section identifier used to open the relevant form.

Initial tasks:

- Retrieve client profile
- Configure account
- Assess client profile
- Capture joint-owner information
- Complete risk assessment
- Prepare application summary

Statuses currently projected:

- `PENDING`
- `IN_PROGRESS`
- `ACTION_REQUIRED`
- `COMPLETED`

Important lifecycle rules:

- Client retrieval and profile assessment are marked complete only when their workflow outputs exist.
- Account configuration is shown as complete only when the product and registration are present.
- Conversationally supplied joint-owner data does not complete the task; explicit joint-owner form submission does.
- Conversationally supplied risk values do not complete the risk task; explicit risk form submission does.
- Application summary remains pending until the existing review summary is prepared.

## Human control model

- The agent may retrieve and prepare information within the configured POC capabilities.
- The advisor may provide facts conversationally, but those values remain subject to explicit structured submission where required.
- Deterministic validation runs before required form submissions are accepted.
- Application review and draft creation retain the existing explicit approval interrupt.
- No autonomous approval or real account opening is introduced.

## Delivery sequence

### Increment 1 — Copilot experience
- Replace the generic workspace shell with the focused Wealth Account Opening Copilot.
- Keep conversation history and the next recommended action on the left.
- Keep application summary, journey progress and manual section navigation on the right.
- Render the selected structured form in the right panel.
- Preserve the advisor's ability to switch between chat and manual work without losing context.

### Increment 2 — Workflow-backed execution plan
- Project the six initial tasks from LangGraph state.
- Update statuses when workflow state changes.
- Link advisor-action tasks to the relevant structured form.
- Preserve explicit submission semantics for joint-owner and risk information.

### Increment 3 — Improve conversational capture
- Support follow-up capture from the dashboard conversation.
- Prefill the relevant form without silently submitting it.
- Preserve validation and approval boundaries.

### Increment 4 — Review and recovery
- Present the existing application summary in the copilot flow.
- Preserve checkpoint/resume behaviour and fresh-review requirements after edits.
- Add end-to-end coverage for the full objective-to-review journey.

A separate persistent task registry, specialist-agent orchestration, Java API integration and broader advisor workspace capabilities are deferred until this focused experience is proven.

## Acceptance criteria

- Advisor can initiate the sample joint brokerage objective from the copilot.
- The workflow retrieves and assesses the existing client profile.
- The execution plan reflects workflow state, not fabricated activity.
- Joint-owner and risk actions are clearly visible and open the relevant forms.
- Conversational capture can prefill information but does not bypass required form submission.
- Existing AG-UI streaming, forms, checkpointing and approval interrupts continue to work.
- Existing backend and frontend regression suites remain green.
