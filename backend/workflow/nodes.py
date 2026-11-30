from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from langchain_core.messages import AnyMessage, HumanMessage, AIMessage
from langgraph.types import interrupt
from integrations.llm.model_client import (
    extract_account_request,
    extract_risk_assessment,
    extract_product_features,
    extract_active_form_fields,
    answer_journey_question,
    model,
)
from domain.requirements import build_registration_requirements, build_product_feature_requirements
from domain.assessment import assess_application
from .state import AccountOpeningState
from presentation.ui_projection import build_journey_status, build_application_review_sections
from application.request_extraction import extract_request_data
from application.request_pipeline import prepare_validated_request
from application.state_updates import build_state_updates


logger = logging.getLogger(__name__)


EDITABLE_FIELDS = {
    "client_id": "client_id",
    "account_type": "account_type",
    "ownership": "ownership",
    "joint_owner_name": "joint_owner_name",
    "joint_owner_tax_residency": "joint_owner_tax_residency",
    "account_nickname": "account_nickname",
    "margin_option": "margin_option",
}



def latest_user_text(messages: list[AnyMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            content = message.content
            return content if isinstance(content, str) else str(content)
    return ""

def extract_value(pattern: str, text: str, default: str = "") -> str:
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1).strip() if match else default

async def understand_request(state: AccountOpeningState) -> dict[str, Any]:
    text = latest_user_text(state.get("messages", []))
    form_submission = text.startswith("POC_FORM_SUBMISSION:")
    extracted = parse_form_submission(text) if form_submission else {}
    assistant_answer = ""

    if text and not form_submission:
        extracted, assistant_answer = await extract_request_data(
            text,
            state,
            model_enabled=model is not None,
            extract_account_request_fn=extract_account_request,
            extract_risk_assessment_fn=extract_risk_assessment,
            extract_product_features_fn=extract_product_features,
            extract_active_form_fields_fn=extract_active_form_fields,
            answer_journey_question_fn=answer_journey_question,
        )

    request_context = prepare_validated_request(
        state,
        extracted,
        form_submission=form_submission,
        active_widget=str(state.get("ui", {}).get("widgetId", "")),
    )
    updates = build_state_updates(
        state,
        extracted=extracted,
        text=text,
        actions=request_context.actions,
        form_submission=form_submission,
        assistant_answer=assistant_answer,
        submitted_risk=request_context.risk_assessment,
        submitted_features=request_context.product_features,
    )

    logger.warning(
        "JOINT OWNER DIAGNOSTIC | extracted=%s | updates=%s",
        {
            "name": extracted.get("joint_owner_name"),
            "tax_residency": extracted.get("joint_owner_tax_residency"),
        },
        {
            "name": updates.get("joint_owner_name"),
            "tax_residency": updates.get("joint_owner_tax_residency"),
            "ownership": updates.get("ownership"),
        },
    )

    return updates

def parse_form_submission(text: str) -> dict[str, Any]:
    """Parse the structured payload emitted by the Angular form client."""
    try:
        payload = json.loads(text.split(":", 1)[1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise ValueError("The submitted account setup form could not be read.") from exc
    if not isinstance(payload, dict):
        raise ValueError("The submitted account setup form must be a JSON object.")
    return payload

def prepare_application_dashboard(state: AccountOpeningState) -> dict[str, Any]:
    """Render the dashboard, or move directly to review when all sections are complete."""
    status = build_journey_status(state)
    required_sections = [
        section for section in status.get("sections", [])
        if section.get("id") != "SUMMARY"
    ]
    if required_sections and all(
        section.get("status") == "COMPLETED" for section in required_sections
    ):
        # Once every preparation section is complete, make the consolidated
        # review the default destination. prepare_ui creates the explicit
        # approval interrupt; no draft is created until the advisor approves.
        return prepare_ui(state)

    profile = state.get("client_profile", {})
    ui = {
        "mode": "SUMMARY",
        "widgetId": "APPLICATION_DASHBOARD",
        "title": "Account opening workspace",
        "description": "Review the status of each section. Open any section to confirm existing information or complete required fields.",
        "fields": [],
        "data": {
            "clientId": state.get("client_id", ""),
            "clientName": profile.get("displayName", ""),
            "productType": state.get("product_type", state.get("account_type", "")) or "Not selected",
            "registrationType": state.get("ownership", "INDIVIDUAL"),
            "accountNickname": state.get("account_nickname", "Brokerage 1"),
            "kycStatus": profile.get("kycStatus", "UNKNOWN"),
        },
        "approvalRequired": False,
    }
    ui["journeyStatus"] = status
    return {"ui": ui, "journey_status": status,
            "messages": [AIMessage(content="I will prepare the application. I'll retrieve the available client information, configure the account, identify missing details and prepare the sections requiring your confirmation.")]}

def prepare_joint_owner_capture(state: AccountOpeningState) -> dict[str, Any]:
    return {
        "ui": {
            "mode": "FORM",
            "widgetId": "JOINT_OWNER_FORM",
            "title": "Joint owner information",
            "description": "Complete the required joint-owner details for this joint registration.",
            "fields": [
                {"name": "jointOwnerName", "label": "Joint owner full name", "type": "text", "required": True, "defaultValue": state.get("joint_owner_name", "")},
                {"name": "jointOwnerTaxResidency", "label": "Joint owner tax residency", "type": "text", "required": True, "defaultValue": state.get("joint_owner_tax_residency", "")},
            ],
        },
        "messages": [AIMessage(content="The account setup is saved. Please provide the joint owner's full name and tax residency to continue.")],
    }

def open_dashboard_section(state: AccountOpeningState) -> dict[str, Any]:
    """Open a requested section without advancing or completing other sections."""
    section = str(state.get("requested_section", "")).upper()
    if section == "DASHBOARD":
        return prepare_application_dashboard(state)
    if section == "PROFILE":
        return prepare_profile_assessment(state)
    if section == "ACCOUNT_DETAILS":
        ownership = str(state.get("ownership", "INDIVIDUAL")).upper()
        joint_required = ownership in {"JOINT", "JOINT_TOD"}
        account_missing = assess_application(state)["missing_fields"]["ACCOUNT_DETAILS"]
        joint_capture_pending = joint_required and any(
            key in account_missing for key in ("jointOwnerName", "jointOwnerTaxResidency")
        )
        if (state.get("account_setup_complete") or state.get("product_type") or state.get("account_type")) and joint_capture_pending:
            return prepare_joint_owner_capture(state)
        return prepare_account_setup(state)
    if section == "RISK_PROFILE":
        return prepare_risk_assessment(state)
    if section == "FEATURES":
        if not state.get("product_type") and not state.get("account_type"):
            raise ValueError("Select an account product in Account Details before opening Product Features.")
        return prepare_product_features(state)
    if section == "SUMMARY":
        status = build_journey_status(state)
        incomplete = [item["label"] for item in status["sections"]
                      if item["id"] != "SUMMARY" and item["status"] != "COMPLETED"]
        if incomplete:
            # Allow the advisor to inspect a consolidated, read-only summary
            # even when requirements remain outstanding. Draft approval remains
            # unavailable until every mandatory section is complete.
            profile = state.get("client_profile", {})
            preview_ui = {
                "mode": "SUMMARY",
                "widgetId": "APPLICATION_SUMMARY",
                "title": "Application summary preview",
                "description": (
                    "This summary consolidates the information captured so far. "
                    "Outstanding requirements are highlighted below; draft approval "
                    "will become available once they are completed."
                ),
                "fields": [],
                "data": {
                    "clientId": state.get("client_id", ""),
                    "clientName": profile.get("displayName", ""),
                    "accountType": state.get("account_type", ""),
                    "productType": state.get("product_type", state.get("account_type", "")),
                    "accountNickname": state.get("account_nickname", ""),
                    "marginOption": state.get("margin_option", "NONE"),
                    "ownership": state.get("ownership", ""),
                    "jointOwnerName": state.get("joint_owner_name", "") or "—",
                    "jointOwnerTaxResidency": state.get("joint_owner_tax_residency", "") or "—",
                    "beneficiaryName": state.get("beneficiary_data", {}).get("beneficiaryFullName", "Not provided"),
                    "beneficiaryRelationship": state.get("beneficiary_data", {}).get("beneficiaryRelationship", "Not provided"),
                    "riskAssessment": state.get("risk_assessment", {}),
                    "productFeatures": state.get("product_features", {}),
                    "kycStatus": profile.get("kycStatus", "UNKNOWN"),
                    "reviewSections": build_application_review_sections(state),
                    "outstandingRequirements": incomplete,
                },
                "approvalRequired": False,
                "journeyStatus": status,
            }
            return {
                "ui": preview_ui,
                "journey_status": status,
                "messages": [AIMessage(content=(
                    "Here is the consolidated application summary preview. "
                    "Outstanding requirements: " + ", ".join(incomplete)
                    + ". Complete them before requesting draft approval."
                ))],
            }
        return prepare_ui(state)
    raise ValueError(f"Unsupported application section: {section!r}")

def publish_journey_status(state: AccountOpeningState) -> dict[str, Any]:
    """Attach the same backend-calculated journey model to every rendered widget."""
    logger.warning(
        "JOINT OWNER BEFORE STATUS | name=%r | residency=%r | ownership=%r",
        state.get("joint_owner_name"),
        state.get("joint_owner_tax_residency"),
        state.get("ownership"),
    )
    journey_status = build_journey_status(state)
    ui = dict(state.get("ui", {}))
    ui["journeyStatus"] = journey_status
    return {"ui": ui, "journey_status": journey_status}

def prepare_account_setup(state: AccountOpeningState) -> dict[str, Any]:
    ui = {
        "mode": "FORM",
        "widgetId": "ACCOUNT_SETUP_FORM",
        "title": "Set up your account",
        "description": "Confirm the product, registration and account preferences to begin.",
        "fields": [
            {"name": "productType", "label": "Product type", "type": "select", "required": True, "options": ["BROKERAGE", "CREDIT_FACILITY"], "defaultValue": state.get("product_type", "")},
            {"name": "registrationType", "label": "Registration type", "type": "select", "required": True, "options": ["INDIVIDUAL", "INDIVIDUAL_TOD", "JOINT", "JOINT_TOD"], "defaultValue": state.get("ownership", "INDIVIDUAL")},
            {"name": "accountNickname", "label": "Account nickname", "type": "text", "required": True, "placeholder": "Account nickname", "defaultValue": state.get("account_nickname") or "Brokerage 1"},
            {"name": "marginOption", "label": "Margin option", "type": "select", "required": True, "options": ["NONE", "MARGIN"], "defaultValue": state.get("margin_option", "NONE")},
        ],
        "data": {"clientId": state.get("client_id", "C12345")}
    }
    return {"ui": ui, "messages": [AIMessage(content="Let's confirm the account setup. I'll retrieve the existing client profile after you continue.")]}

async def retrieve_client(
    state: AccountOpeningState,
    client_api: Any | None = None,
) -> dict[str, Any]:
    """Retrieve the authoritative client profile through the Experience API adapter."""
    client_id = state.get("client_id", "C12345")
    if client_api is None:
        raise RuntimeError("Client Experience API adapter was not configured.")
    profile = await client_api.get_client_profile(client_id)
    return {"client_profile": profile}

def assess_client_profile(state: AccountOpeningState) -> dict[str, Any]:
    """Classify profile completeness using deterministic required-field rules.

    Confirmed values are held separately from the source profile. The source
    response is never mutated by application-level corrections.
    """
    profile = state.get("client_profile", {})
    confirmed = state.get("confirmed_profile_data", {})
    personal = profile.get("personalDetails") or {}
    residential = (profile.get("addresses") or {}).get("residential") or {}
    tax_residencies = profile.get("taxResidencies") or []
    tax = tax_residencies[0] if tax_residencies else {}
    employment = profile.get("employment") or {}
    investment = profile.get("investmentProfile") or {}
    definitions = [
        ("Personal details", personal, ["firstName", "lastName", "dateOfBirth", "email", "phone"],
         {"firstName", "lastName", "dateOfBirth", "email", "phone"}),
        ("Residential address", residential, ["line1", "line2", "city", "state", "postalCode", "country"],
         {"line1", "city", "postalCode", "country"}),
        ("Tax residency", tax, ["country", "taxIdType", "taxIdMasked", "status"], {"country"}),
        ("Employment", employment, ["status", "occupation", "employerName", "industry"], {"status", "occupation"}),
        ("Investment profile", investment, ["experienceLevel", "investmentObjectives", "riskTolerance", "annualIncomeRange", "netWorthRange"],
         {"experienceLevel", "investmentObjectives", "riskTolerance"}),
    ]
    completed = [
        {"label": "Client identity", "value": f"{profile.get('displayName', '')} ({profile.get('clientId', '')})"},
        {"label": "KYC status (retrieved; not an approval)", "value": str(profile.get("kycStatus", "UNKNOWN"))},
    ]
    confirmations: list[dict[str, str]] = []
    actions: list[dict[str, str]] = []
    sections: list[dict[str, Any]] = []
    for name, values, fields, required in definitions:
        rows: list[dict[str, str]] = []
        missing_required = False
        for field in fields:
            path = f"{name}|{field}"
            value = confirmed.get(path, values.get(field))
            present = value is not None and value != "" and value != []
            label = field.replace("firstName", "First name").replace("lastName", "Last name").replace("dateOfBirth", "Date of birth").replace("taxIdType", "Tax ID type").replace("taxIdMasked", "Tax ID").replace("investmentObjectives", "Investment objectives")
            display = ", ".join(map(str, value)) if isinstance(value, list) else (str(value) if present else "Not provided")
            rows.append({"name": field, "label": label, "value": display,
                         "required": field in required, "missing": field in required and not present})
            if present:
                confirmations.append({"label": f"{name}: {label}", "value": display, "field": path, "required": field in required})
            elif field in required:
                missing_required = True
                actions.append({"label": f"{name}: {label}", "value": "Required", "field": path, "required": True})
        sections.append({"name": name, "status": "ACTION_REQUIRED" if missing_required else "CONFIRMATION_REQUIRED" if any(r["value"] != "Not provided" for r in rows) else "NOT_PROVIDED", "fields": rows})
    return {"profile_assessment": {"completed": completed, "confirmationRequired": confirmations,
            "actionRequired": actions, "sections": sections, "isComplete": not actions}}

def prepare_profile_capture(state: AccountOpeningState) -> dict[str, Any]:
    """Build a form containing only profile fields that need confirmation or completion."""
    assessment = state.get("profile_assessment", {})
    fields: list[dict[str, Any]] = []
    confirmed = state.get("confirmed_profile_data", {})
    for item in assessment.get("confirmationRequired", []) + assessment.get("actionRequired", []):
        fields.append({
            "name": item["field"],
            "label": item["label"],
            "type": "text",
            "required": bool(item.get("required")),
            "placeholder": "Enter value" if item.get("value") == "Required" else "Confirm or correct the retrieved value",
            "defaultValue": "" if item.get("value") == "Required" else str(item.get("value", "")),
        })
    ui = {
        "mode": "FORM",
        "widgetId": "PROFILE_DATA_CAPTURE",
        "title": "Confirm or complete client information",
        "description": "Only missing mandatory and populated confirmation-required fields are shown. Your entries are stored as application data; the source client profile is not overwritten.",
        "fields": fields,
        "data": {"clientId": state.get("client_id", "")},
    }
    return {"ui": ui, "messages": [AIMessage(content="Please confirm or correct the populated fields and complete the mandatory fields shown.")]}

def prepare_profile_assessment(state: AccountOpeningState) -> dict[str, Any]:
    assessment = state.get("profile_assessment", {})
    ui = {"mode": "SUMMARY", "widgetId": "PROFILE_ASSESSMENT",
          "title": "Review existing client profile",
          "description": "Review the information retrieved from the Client Experience API. Confirm it before continuing.",
          "fields": [], "data": assessment, "approvalRequired": False}
    return {"ui": ui, "messages": [AIMessage(content=(
        f"Client profile retrieved. {len(assessment.get('confirmationRequired', []))} attributes need confirmation; "
        f"{len(assessment.get('actionRequired', []))} required attributes need attention."
    ))]}

def determine_requirements(state: AccountOpeningState) -> dict[str, Any]:
    """Resolve the registration-specific requirement matrix.

    This node classifies requirements only. Primary-owner data and client-profile
    confirmation are handled by the profile gate; joint-owner capture is conditional,
    and optional beneficiary capture follows when owner requirements are satisfied.
    Risk-assessment capture remains a later mandatory journey gate.
    """
    registration_type = state.get("ownership", "INDIVIDUAL")
    requirements = build_registration_requirements(registration_type)

    missing: list[str] = []
    joint_requirement = next(
        item for item in requirements["requirements"]
        if item["key"] == "JOINT_OWNER_DETAILS"
    )
    if joint_requirement["required"]:
        if not state.get("joint_owner_name"):
            missing.append("jointOwnerName")
        if not state.get("joint_owner_tax_residency"):
            missing.append("jointOwnerTaxResidency")

    return {
        "missing_fields": missing,
        "requirements_assessment": requirements,
    }

def prepare_risk_assessment(state: AccountOpeningState) -> dict[str, Any]:
    """Collect and confirm mandatory risk-profile inputs; do not score suitability."""
    current = state.get("risk_assessment", {})
    objectives = current.get("investmentObjectives", "")
    if isinstance(objectives, list):
        objectives = ", ".join(str(value) for value in objectives)
    risk_tolerance = current.get("riskTolerance", "")
    fields = [
        {"name": "investmentObjectives", "label": "Investment objectives (comma-separated)", "type": "text", "required": True, "defaultValue": str(objectives or ""), "placeholder": "e.g. GROWTH, INCOME"},
        {"name": "riskTolerance", "label": "Risk comfort level", "type": "select", "required": True, "options": ["CONSERVATIVE", "MODERATE", "AGGRESSIVE"], "defaultValue": risk_tolerance},
        {"name": "investmentTimeHorizon", "label": "Investment time horizon", "type": "select", "required": True, "options": ["UNDER_3_YEARS", "3_TO_5_YEARS", "5_TO_10_YEARS", "OVER_10_YEARS"], "defaultValue": current.get("investmentTimeHorizon", "")},
        {"name": "liquidityNeeds", "label": "Liquidity needs", "type": "select", "required": True, "options": ["LOW", "MEDIUM", "HIGH"], "defaultValue": current.get("liquidityNeeds", "")},
    ]
    ui = {
        "mode": "FORM",
        "widgetId": "RISK_ASSESSMENT_FORM",
        "title": "Investment risk assessment",
        "description": "Provide the client's investment objectives, time horizon, liquidity needs and risk tolerance. Fields remain blank until selected here or explicitly provided in chat. This step records client-provided information; it does not determine suitability or recommend investments.",
        "fields": fields,
        "data": {"clientId": state.get("client_id", ""), "mandatory": True},
    }
    return {"ui": ui, "messages": [AIMessage(content="Please provide all required risk-assessment fields. Nothing is prefilled from the existing client profile.")]}

def prepare_product_features(state: AccountOpeningState) -> dict[str, Any]:
    """Render the product-specific feature form from deterministic requirements."""
    product_type = state.get("product_type", state.get("account_type", ""))
    schema = build_product_feature_requirements(product_type)
    existing = state.get("product_features", {})
    fields = []
    for definition in schema["fields"]:
        field = dict(definition)
        default_value = existing.get(field["name"], field.get("defaultValue", ""))
        field["defaultValue"] = str(default_value)
        fields.append(field)
    title = "Brokerage features" if product_type == "BROKERAGE" else "Credit facility details"
    description = (
        "Capture brokerage account preferences. Detailed option sets and business rules remain with the relevant product and downstream services."
        if product_type == "BROKERAGE"
        else "Provide the requested facility amount, proposed collateral and intended purpose. These are requests only and do not represent credit approval or collateral acceptance."
    )
    ui = {
        "mode": "FORM",
        "widgetId": "PRODUCT_FEATURES_FORM",
        "title": title,
        "description": description,
        "fields": fields,
        "data": {"productType": product_type, "mandatory": True},
    }
    return {"ui": ui, "messages": [AIMessage(content=f"Please complete the required {product_type.replace('_', ' ').lower()} product details.")]}

def prepare_beneficiary_capture(state: AccountOpeningState) -> dict[str, Any]:
    """Offer an optional single-beneficiary capture step for every registration."""
    beneficiary = state.get("beneficiary_data", {})
    ui = {
        "mode": "FORM",
        "widgetId": "BENEFICIARY_CAPTURE",
        "title": "Beneficiary details (optional)",
        "description": "You may add one beneficiary now or skip this step and continue. Beneficiary details are optional for every supported registration type in this POC.",
        "fields": [
            {"name": "beneficiaryFullName", "label": "Beneficiary full name", "type": "text", "required": False, "defaultValue": beneficiary.get("beneficiaryFullName", ""), "placeholder": "Full name"},
            {"name": "beneficiaryRelationship", "label": "Relationship to account owner", "type": "text", "required": False, "defaultValue": beneficiary.get("beneficiaryRelationship", ""), "placeholder": "e.g. spouse, child"},
            {"name": "beneficiaryDateOfBirth", "label": "Beneficiary date of birth", "type": "date", "required": False, "defaultValue": beneficiary.get("beneficiaryDateOfBirth", "")},
        ],
        "data": {"clientId": state.get("client_id", ""), "optional": True},
    }
    return {"ui": ui, "messages": [AIMessage(content="Beneficiary details are optional. Add them if available, or skip to continue.") ]}

def prepare_ui(state: AccountOpeningState) -> dict[str, Any]:
    if state.get("missing_fields"):
        ui = {
            "mode": "FORM",
            "widgetId": "JOINT_OWNER_FORM",
            "title": "Joint owner information",
            "description": "Complete the required information before reviewing the application.",
            "fields": [
                {
                    "name": "jointOwnerName",
                    "label": "Joint owner full name",
                    "type": "text",
                    "required": True,
                    "placeholder": "e.g. Jordan Morgan",
                    "defaultValue": state.get("joint_owner_name", ""),
                },
                {
                    "name": "jointOwnerTaxResidency",
                    "label": "Joint owner tax residency",
                    "type": "text",
                    "required": True,
                    "placeholder": "e.g. Singapore",
                    "defaultValue": state.get("joint_owner_tax_residency", ""),
                },
            ],
        }
        message = (
            f"I found client {state['client_profile']['displayName']} ({state['client_id']}). "
            f"The client profile reports KYC status {state['client_profile'].get('kycStatus', 'UNKNOWN')}. Please provide the joint owner's name and tax residency."
        )
        return {"ui": ui, "approval_status": "", "approval_requested": False, "messages": [AIMessage(content=message)]}

    profile = state.get("client_profile", {})
    revision = int(state.get("review_revision", 0)) + 1
    ui = {
        "mode": "SUMMARY",
        "widgetId": "APPLICATION_SUMMARY",
        "title": "Review application details",
        "description": "Review the latest details. Any change requires a fresh confirmation.",
        "fields": [],
        "data": {
            "clientId": state.get("client_id", ""),
            "clientName": profile.get("displayName", ""),
            "accountType": state.get("account_type", ""),
            "productType": state.get("product_type", state.get("account_type", "")),
            "accountNickname": state.get("account_nickname", ""),
            "marginOption": state.get("margin_option", "NONE"),
            "ownership": state.get("ownership", ""),
            "jointOwnerName": state.get("joint_owner_name", "") or "—",
            "jointOwnerTaxResidency": state.get("joint_owner_tax_residency", "") or "—",
            "beneficiaryName": state.get("beneficiary_data", {}).get("beneficiaryFullName", "Not provided"),
            "beneficiaryRelationship": state.get("beneficiary_data", {}).get("beneficiaryRelationship", "Not provided"),
            "riskAssessment": state.get("risk_assessment", {}),
        "productFeatures": state.get("product_features", {}),
            "productFeatures": state.get("product_features", {}),
            "kycStatus": profile.get("kycStatus", "UNKNOWN"),
            "requirements": "; ".join(
                f"{item['label']}: {item['status']}"
                for item in state.get("requirements_assessment", {}).get("requirements", [])
            ),
            "reviewVersion": revision,
            "reviewSections": build_application_review_sections(state),
        },
        "approvalRequired": True,
    }
    message = "Here is the current application summary. You can request a change or explicitly confirm or reject it."
    return {
        "ui": ui,
        "approval_status": "PENDING",
        "approval_requested": True,
        "review_action": "",
        "review_revision": revision,
        "draft_idempotency_key": uuid.uuid4().hex,
        "messages": [AIMessage(content=message)],
    }

def regex_edit_extraction(text: str) -> dict[str, str]:
    """Small deterministic fallback for common conversational edits."""
    patterns = {
        "client_id": r"\bclient\s+(?:id\s+)?([A-Z0-9-]+)",
        "account_type": r"account type\s+(?:to|is)\s+(BROKERAGE|CREDIT_FACILITY)",
        "ownership": r"ownership\s+(?:to|is)\s+(JOINT_TOD|JOINT|INDIVIDUAL_TOD|INDIVIDUAL)",
        "joint_owner_name": r"(?:joint owner|co-owner)(?: name)?\s+(?:to|is)\s+([A-Za-z][A-Za-z .'-]+?)(?:\.|,|;|$)",
        "joint_owner_tax_residency": r"(?:joint owner(?:'s)? )?tax residency\s+(?:to|is)\s+([A-Za-z][A-Za-z .'-]+?)(?:\.|,|;|$)",
        "account_nickname": r"(?:account nickname|nickname)\s+(?:to|is)\s+([A-Za-z0-9][A-Za-z0-9 ._'-]*?)(?:\.|,|;|$)",
        "margin_option": r"margin\s+(?:option\s+)?(?:to|is)\s+(NONE|MARGIN)\b",
    }
    return {
        key: extract_value(pattern, text)
        for key, pattern in patterns.items()
        if re.search(pattern, text, re.IGNORECASE)
    }

async def apply_review_edit(state: AccountOpeningState, decision: dict[str, Any]) -> dict[str, Any]:
    text = str(decision.get("message", "")).strip()
    extracted: dict[str, Any] = {}
    if model is not None and text:
        extracted = await extract_account_request(text)

    # Fill only fields explicitly extracted from this edit request; retain all others.
    fallback = regex_edit_extraction(text)
    updates: dict[str, str] = {}
    for key in EDITABLE_FIELDS:
        value = str(extracted.get(key) or fallback.get(key) or "").strip()
        if value:
            updates[EDITABLE_FIELDS[key]] = value.upper() if key in {
                "account_type", "ownership"
            } else value

    if not updates:
        return {
            "approval_status": "PENDING",
            "review_action": "EDIT",
            "messages": [AIMessage(content="I couldn't identify a specific field change. Please specify the field and its new value, for example: 'Change the account nickname to Brokerage 2'.")],
        }

    # Restrict values to supported POC values. Enterprise APIs remain authoritative.
    if "ownership" in updates and updates["ownership"] not in {"JOINT", "JOINT_TOD", "INDIVIDUAL", "INDIVIDUAL_TOD"}:
        updates.pop("ownership")
    if "account_type" in updates and updates["account_type"] not in {"BROKERAGE", "CREDIT_FACILITY"}:
        updates.pop("account_type")
    if "margin_option" in updates and updates["margin_option"].upper() not in {"NONE", "MARGIN"}:
        updates.pop("margin_option")
    if "margin_option" in updates:
        updates["margin_option"] = updates["margin_option"].upper()

    if not updates:
        return {
            "approval_status": "PENDING",
            "review_action": "EDIT",
            "messages": [AIMessage(content="That value is not supported by this POC. Please use a supported product type or registration type.")],
        }

    if "account_type" in updates:
        updates["product_type"] = updates["account_type"]
    logger_message = ", ".join(f"{key}={value}" for key, value in updates.items())
    return {
        **updates,
        "draft_idempotency_key": "",
        "approval_status": "PENDING",
        "review_action": "EDIT",
        "requested_section": "SUMMARY",
        "application": {},
        "messages": [AIMessage(content=f"I've updated the requested details ({logger_message}). Rechecking the application and preparing a new summary. Your previous review is no longer valid.")],
    }

async def await_human_approval(state: AccountOpeningState) -> dict[str, Any]:
    # No side effects occur before interrupt; LangGraph may re-run this node on resume.
    if state.get("approval_status") != "PENDING":
        raise ValueError("There is no pending application review to resume.")

    decision = interrupt({
        "kind": "ACCOUNT_OPENING_REVIEW",
        "message": "You can request a change, confirm the draft or reject the application.",
        "application": state.get("ui", {}).get("data", {}),
        "reviewVersion": state.get("review_revision", 1),
    })

    if isinstance(decision, dict) and decision.get("action") == "APPROVE" and decision.get("approved") is True:
        return {
            "approval_status": "APPROVED",
            "approval_requested": False,
            "review_action": "APPROVE",
            "messages": [AIMessage(content="Application review confirmed. Sending the approved application to the Draft Application API.")],
        }

    if isinstance(decision, dict) and decision.get("action") == "EDIT":
        return {
            **(await apply_review_edit(state, decision)),
            "approval_requested": False,
        }

    return {
        "approval_status": "REJECTED",
        "approval_requested": False,
        "review_action": "REJECT",
        "ui": {
            "mode": "ALERT",
            "widgetId": "INFORMATION_ALERT",
            "title": "Application not approved",
            "description": "No draft was created. Start a new account-opening request if you want to make changes and review again.",
            "fields": [],
            "data": {"status": "REJECTED"},
        },
        "messages": [AIMessage(content="The application was not approved. No draft was created.")],
    }

async def create_draft(
    state: AccountOpeningState,
    draft_api: Any | None = None,
) -> dict[str, Any]:
    """Call the authoritative Draft Application API only after explicit approval."""
    if state.get("approval_status") != "APPROVED":
        raise ValueError("Draft creation blocked: explicit application approval is required.")
    if draft_api is None:
        raise RuntimeError("Draft Application API adapter was not configured.")

    idempotency_key = state.get("draft_idempotency_key")
    if not idempotency_key:
        raise ValueError("Draft creation blocked: idempotency key is missing.")

    application_request: dict[str, Any] = {
        "clientId": state["client_id"],
        "accountType": state["account_type"],
        "productType": state.get("product_type", state["account_type"]),
        "registrationType": state["ownership"],
        "accountNickname": state.get("account_nickname", ""),
        "marginOption": state.get("margin_option", "NONE"),
        "ownership": state["ownership"],
        "applicationData": state.get("application_data", {}),
        "riskAssessment": state.get("risk_assessment", {}),
    }
    if state.get("ownership") in {"JOINT", "JOINT_TOD"}:
        application_request["jointOwner"] = {
            "name": state.get("joint_owner_name", ""),
            "taxResidency": state.get("joint_owner_tax_residency", ""),
        }
    beneficiary = state.get("beneficiary_data", {})
    if beneficiary:
        application_request["beneficiaries"] = [{
            "fullName": beneficiary.get("beneficiaryFullName", ""),
            "relationship": beneficiary.get("beneficiaryRelationship", ""),
            "dateOfBirth": beneficiary.get("beneficiaryDateOfBirth", ""),
        }]

    draft = await draft_api.create_draft(application_request, idempotency_key)
    logger_message = (
        f"Account-opening draft {draft['applicationId']} was created successfully. "
        "The Draft Application API returned the authoritative draft identifier and status."
    )
    return {
        "application": draft,
        "ui": {
            "mode": "COMPLETE",
            "widgetId": "DRAFT_CONFIRMATION",
            "title": "Draft created",
            "description": (
                "A mock draft was created by the local adapter."
                if getattr(draft_api, "mode", "mock") == "mock"
                else "A draft was created by the Java Draft Application Experience API. No account has been submitted or opened."
            ),
            "fields": [],
            "data": {
                "applicationId": draft["applicationId"],
                "status": draft["status"],
                "clientId": draft["clientId"],
            },
        },
        "messages": [AIMessage(content=logger_message)],
    }
