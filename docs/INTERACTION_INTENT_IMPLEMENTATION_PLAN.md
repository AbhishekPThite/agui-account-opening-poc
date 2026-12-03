# Interaction Intent Contract — Implementation Plan

## Objective

Introduce a versioned, intent-driven contract between the LangGraph account-opening workflow and the Angular advisor workspace.

The agent expresses **what business interaction is required**. The application resolves that intent to approved UI components. Deterministic domain/backend services remain authoritative for business rules, validation, permitted values, authorization and persistence.

This is an incremental enhancement. It must preserve the existing AG-UI streaming, LangGraph workflow, PostgreSQL checkpointing, advisor workspace, forms, journey status and explicit review/approval interrupt.

## Baseline observed on `feature/advisor-agentic-workspace`

- LangGraph state already contains a generic `ui: dict[str, Any]` projection.
- `backend/presentation/ui_projection.py` builds journey status and advisor-visible execution-plan projections.
- `backend/workflow/nodes.py` creates UI payloads using fields such as `mode`, `widgetId`, `title`, `description`, `fields`, `data` and `approvalRequired`.
- `backend/workflow/graph.py` coordinates request interpretation, section navigation, data retrieval, assessment and approval.
- The Angular workspace already has an AG-UI client/event processor, journey-state service, widget interaction service, models and widget components.
- `docs/ADVISOR_AGENTIC_WORKSPACE.md` explicitly requires conversational prefill not to submit mandatory forms or grant approval; the execution plan is a projection of authoritative workflow state, not a separate task registry.

The new contract should formalize and safely evolve these seams. It should not duplicate the existing journey-status or execution-plan models.

## Scope

### In scope

1. Define a typed, versioned interaction intent model.
2. Define a small controlled catalogue of business interaction types.
3. Validate agent-proposed intents against allowlists and authoritative backend schemas.
4. Resolve valid intents to existing Angular widgets/components.
5. Carry the intent and corresponding advisor response through the existing AG-UI interaction flow.
6. Add unit, contract and integration tests.
7. Document ownership, lifecycle, compatibility and error handling.

### Out of scope

- Replacing LangGraph or the current workflow graph.
- Replacing AG-UI.
- Arbitrary LLM-generated Angular components, HTML, CSS or executable code.
- Letting an LLM define authoritative validation, required fields, permitted values, eligibility or authorization.
- A separate persistent task registry.
- A2UI protocol adoption as a prerequisite. A2UI can be evaluated later as a wire-format/interoperability option.
- Real account opening or production integrations.

## Target responsibility split

| Concern | Owner |
|---|---|
| Determine the next business interaction | LangGraph workflow / agent |
| Propose interaction intent | Agent, constrained by workflow |
| Workflow context and progression | LangGraph |
| Field definitions, requiredness, options and validation | Domain/backend schemas and services |
| Intent validation and policy enforcement | Backend application layer |
| Map intent to approved component | Angular interaction resolver |
| Layout, design system, accessibility and rendering | Angular |
| Streaming and event transport | AG-UI |
| Persistence and approval decisions | Existing backend workflow/services |

The agent must never authorize an action simply by including it in an intent payload. Backend policy and workflow state independently authorize every action.

## Initial interaction catalogue

Start with the smallest set needed by the existing account-opening journey:

- `COLLECT_CUSTOMER_INFO`
- `COLLECT_RISK_PROFILE`
- `COLLECT_JOINT_OWNER_INFO`
- `CONFIRM_ACCOUNT_OPTIONS`
- `REVIEW_APPLICATION`
- `DISPLAY_VALIDATION_ERRORS`
- `DISPLAY_INFORMATION`

These are business interaction types, not Angular component names. The Angular resolver maps each supported type to an approved existing widget.

## Contract v1 — proposed shape

```json
{
  "contract_version": "1.0",
  "intent_id": "uuid",
  "intent_type": "COLLECT_RISK_PROFILE",
  "context": {
    "journey_id": "application-id",
    "section_id": "RISK_PROFILE",
    "correlation_id": "request-id"
  },
  "requirements": {
    "schema_ref": "risk-profile-v1",
    "field_ids": [
      "investmentObjectives",
      "investmentTimeHorizon",
      "liquidityNeeds",
      "riskTolerance"
    ]
  },
  "presentation_hints": {
    "emphasis": "ACTION_REQUIRED"
  },
  "requested_actions": [
    "SAVE",
    "CONTINUE"
  ]
}
```

### Contract rules

- `contract_version` and `intent_type` are required and validated.
- `intent_id` is unique per requested interaction and supports correlation/idempotency.
- `journey_id` and `section_id` are checked against current workflow state.
- `schema_ref` references an application/backend-owned schema. It is not an instruction to trust model-generated definitions.
- `field_ids` must be a subset of fields authorized by the referenced schema and current journey state.
- `requested_actions` are requests only; the server intersects them with actions currently allowed by workflow state and authorization policy.
- Presentation hints are optional, enumerated and non-authoritative.
- No raw component names, HTML, CSS, JavaScript, arbitrary URLs or executable instructions are accepted.
- Unknown versions, intent types, fields or actions fail closed with a typed validation error and safe fallback to existing UI behaviour.

## Response and lifecycle

Keep the advisor response distinct from the intent request.

Suggested lifecycle values:

- `REQUESTED`
- `VALIDATED`
- `PRESENTED`
- `SUBMITTED`
- `COMPLETED`
- `REJECTED`
- `CANCELLED`
- `EXPIRED`

The server/workflow owns authoritative lifecycle transitions. The browser may report presentation and user-submission events, but cannot mark a business task complete. Completion follows successful deterministic validation and the existing LangGraph state transition.

A submitted response should include the `intent_id`, `journey_id`, `section_id`, contract version and submitted field values. The backend validates the data against the authoritative schema before updating workflow state.

## Implementation increments

### Increment 1 — Contract and catalogue (backend)

- Inspect current Pydantic version and existing domain/application model conventions.
- Add an interaction-intent package under the existing backend layering, preferably `backend/application/interaction_intent/` (models, enums, validation and catalogue).
- Add typed Pydantic models for intent, context, requirements, hints, requested actions and lifecycle.
- Define enums for the initial intent/action/lifecycle catalogue.
- Add a registry mapping intent types to approved schema references and allowed actions.
- Do not change current workflow behaviour in this increment.

**Acceptance:** valid examples parse; invalid versions/types/actions/fields are rejected; models serialize predictably; tests cover schema constraints.

### Increment 2 — Intent projection from workflow

- Identify the existing nodes that already decide the next interaction.
- Derive intent from explicit workflow/domain state, not from a second LLM decision where deterministic state already gives the answer.
- Keep `ui_projection.py` responsible for presentation projections; avoid duplicating execution-plan logic.
- Add an adapter that turns the current UI/widget request into a typed interaction intent.
- Keep existing `ui` payload fields during migration for backward compatibility.

**Acceptance:** the same workflow states produce deterministic, stable intents; current execution plan and journey status remain unchanged.

### Increment 3 — Angular resolver and rendering

- Add TypeScript interfaces matching the versioned contract.
- Add an interaction resolver that maps allowed `intent_type` values to existing widget components.
- Reuse the current widgets, form rendering and widget-interaction service; do not create parallel versions of existing components.
- Add unknown-intent and invalid-contract fallback to the current safe workspace state.
- Keep layouts and design tokens fully application-owned.

**Acceptance:** every initial intent maps to the expected existing component; unsupported intent does not render arbitrary content or break the workspace.

### Increment 4 — AG-UI transport and advisor response

- Carry the typed intent as a structured event/payload through the current AG-UI path.
- Correlate frontend presentation/submission with `intent_id`.
- Return advisor responses using the existing form submission/interruption mechanism.
- Ensure duplicate submissions are idempotent or safely rejected.
- Do not let client-side lifecycle claims complete workflow tasks.

**Acceptance:** intent-to-form-to-response round trip works; existing streaming and checkpoint/resume remain intact.

### Increment 5 — Governance, observability and regression

- Log intent type, schema version, validation outcome, correlation ID and lifecycle transition without logging unnecessary sensitive field values.
- Add contract compatibility tests and negative/security tests.
- Test stale intents, duplicate submissions, unknown fields, unauthorized actions, malformed payloads and unsupported versions.
- Verify conversational prefill still cannot satisfy explicit submission requirements.
- Verify draft creation still requires the existing explicit approval interrupt.
- Run all backend and frontend regression suites.

**Acceptance:** no regression to account-opening workflow, human approval, state persistence or advisor workspace; intent failures fail closed.

## Test matrix

| Scenario | Expected result |
|---|---|
| Supported risk intent | Accepted and mapped to risk-profile widget |
| Supported joint-owner intent for joint account | Accepted and mapped to joint-owner form |
| Joint-owner intent for individual account | Rejected or resolved as not applicable from authoritative state |
| Unknown intent type | Rejected; safe existing UI remains |
| Unsupported contract version | Rejected with compatibility error |
| Field not in schema | Rejected |
| Required field removed/changed by agent | Backend schema remains authoritative |
| Action not allowed at current workflow step | Rejected |
| Stale intent from previous section | Rejected or expired |
| Duplicate submission | Idempotent or rejected without double state mutation |
| Conversational prefill only | Does not complete mandatory structured submission |
| Risk form valid submission | Workflow state updated only after backend validation |
| Draft approval absent | Draft creation remains blocked |
| Existing AG-UI streaming/checkpoint tests | Continue to pass |

## Suggested package layout

Backend (adapt to the repository's current package conventions):

```text
backend/application/interaction_intent/
  __init__.py
  enums.py
  models.py
  catalogue.py
  validator.py
  projector.py
```

Frontend (extend existing models/services rather than parallel infrastructure):

```text
frontend/src/app/
  models/interaction-intent.model.ts
  interaction-intent/
    interaction-intent-resolver.service.ts
    interaction-intent-renderer.component.ts
```

The exact file placement should be confirmed against existing frontend `models`, `widgets`, `journey-state.service.ts` and `widget-interaction.service.ts` before implementation.

## Definition of done

- The contract is versioned, typed, documented and validated server-side.
- The initial intents cover the existing account-opening POC interactions.
- Angular resolves intents only to approved existing components.
- No arbitrary model-generated frontend code is executed.
- Backend business rules, authorization, required fields and permitted actions remain authoritative.
- AG-UI streaming and LangGraph checkpoint/resume continue to work.
- Mandatory form submission and explicit advisor approval controls remain unchanged.
- Full existing backend and frontend regression suites pass.
- An end-to-end test demonstrates objective → workflow decision → interaction intent → Angular widget → advisor response → validated state transition.

## Branch

Implementation branch: `feature/interaction-intent-contract`

Base branch: `feature/advisor-agentic-workspace`
