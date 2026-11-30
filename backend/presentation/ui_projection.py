"""Presentation projections for account-opening UI payloads.

These functions translate domain assessment and workflow state into stable
UI-facing data structures. They do not execute graph nodes or route workflow.
"""
from __future__ import annotations

from typing import Any

from domain.assessment import assess_application
from domain.requirements import build_product_feature_requirements
from workflow.state import AccountOpeningState


def build_execution_plan(state: AccountOpeningState) -> list[dict[str, Any]]:
    """Project the current workflow facts into advisor-visible execution tasks."""
    profile = state.get("client_profile", {})
    profile_assessment = state.get("profile_assessment", {})
    ownership = str(state.get("ownership", "INDIVIDUAL")).upper()
    product_type = str(state.get("product_type") or state.get("account_type") or "")
    joint_required = ownership in {"JOINT", "JOINT_TOD"}
    domain_assessment = assess_application(state)
    joint_missing = domain_assessment["missing_fields"]["ACCOUNT_DETAILS"]
    joint_complete = (
        not any(key in joint_missing for key in ("jointOwnerName", "jointOwnerTaxResidency"))
        if joint_required else True
    )
    joint_data_present = bool(
        state.get("joint_owner_name") and state.get("joint_owner_tax_residency")
    )
    risk_data_present = any(
        state.get("risk_assessment", {}).get(key)
        for key in ("investmentObjectives", "investmentTimeHorizon", "liquidityNeeds", "riskTolerance")
    )
    # Use the domain assessment as the source of truth. Chat-prefilled or
    # form-captured values can satisfy every mandatory field without a separate
    # risk_assessment_completed flag being set.
    risk_complete = domain_assessment["statuses"]["RISK_PROFILE"] == "COMPLETED"
    profile_complete = domain_assessment["statuses"]["PROFILE"] == "COMPLETED"
    account_details_complete = domain_assessment["statuses"]["ACCOUNT_DETAILS"] == "COMPLETED"
    account_configured = bool(product_type and ownership)
    ui_widget = state.get("ui", {}).get("widgetId", "")
    summary_prepared = ui_widget in {"APPLICATION_SUMMARY", "DRAFT_CONFIRMATION"}

    return [
        {
            "id": "RETRIEVE_CLIENT_PROFILE",
            "title": "Retrieve client profile",
            "status": "COMPLETED" if profile else "IN_PROGRESS" if state.get("client_id") else "PENDING",
            "description": (
                "Client API returned existing profile."
                if profile else "Retrieve the existing client profile."
            ),
            "sectionId": "PROFILE",
        },
        {
            "id": "CONFIGURE_ACCOUNT",
            "title": "Configure account",
            "status": "COMPLETED" if account_configured and account_details_complete else "ACTION_REQUIRED" if profile or state.get("client_id") else "PENDING",
            "description": (
                f"{ownership.title()} {product_type.replace('_', ' ').title()}, "
                f"{'margin enabled' if state.get('margin_option') == 'MARGIN' else 'margin not enabled'}."
                if account_configured else "Confirm product, registration and account preferences."
            ),
            "sectionId": "ACCOUNT_DETAILS",
        },
        {
            "id": "ASSESS_CLIENT_PROFILE",
            "title": "Assess client profile",
            "status": "COMPLETED" if profile and profile_complete else "ACTION_REQUIRED" if profile and not profile_complete else "PENDING",
            "description": (
                "Existing information retrieved and assessed."
                if profile and profile_assessment else "Assess the retrieved client information."
            ),
            "sectionId": "PROFILE",
        },
        {
            "id": "CAPTURE_JOINT_OWNER",
            "title": (
                "Provide joint-owner tax residency"
                if state.get("joint_owner_name") and not state.get("joint_owner_tax_residency") else
                "Capture joint-owner information"
            ),
            "status": (
                "COMPLETED" if joint_complete or not joint_required
                else "ACTION_REQUIRED" if account_configured
                else "PENDING"
            ),
            "description": (
                "Joint-owner information captured."
                if joint_complete else
                "Joint-owner details are not required for this registration."
                if not joint_required else
                "Joint-owner details captured and ready for the application summary."
                if joint_data_present else
                (
                    f"Provide the joint-owner tax residency for {state.get('joint_owner_name')} to complete the joint registration. The application summary will consolidate the information."
                    if state.get("joint_owner_name") and not state.get("joint_owner_tax_residency")
                    else "Provide the joint owner's full name and tax residency to complete the joint registration."
                    if not state.get("joint_owner_name") and not state.get("joint_owner_tax_residency")
                    else "Provide the missing joint-owner information to complete the joint registration."
                )
            ),
            "sectionId": "ACCOUNT_DETAILS",
        },
        {
            "id": "COMPLETE_RISK_ASSESSMENT",
            "title": (
                "Review and submit risk assessment"
                if risk_data_present and not risk_complete
                else "Risk assessment captured" if risk_complete
                else "Complete risk assessment"
            ),
            "status": (
                "COMPLETED" if risk_complete
                else "ACTION_REQUIRED" if account_configured and profile
                else "PENDING"
            ),
            "description": (
                "Client-stated investment preferences captured."
                if risk_complete
                else "Review and submit the captured client-stated preferences."
                if risk_data_present else "Client-stated investment preferences required."
            ),
            "sectionId": "RISK_PROFILE",
        },
        {
            "id": "PREPARE_APPLICATION_SUMMARY",
            "title": "Prepare application summary",
            "status": "COMPLETED" if summary_prepared else "PENDING",
            "description": (
                "Application summary is ready for advisor review."
                if summary_prepared else "Prepare the application summary after required information is complete."
            ),
            "sectionId": "SUMMARY",
        },
    ]


def build_journey_status(state: AccountOpeningState) -> dict[str, Any]:
    """Project domain assessment into the dashboard's journey-status UI contract."""
    assessment = assess_application(state)
    widget_id = state.get("ui", {}).get("widgetId", "")
    current_by_widget = {
        "APPLICATION_DASHBOARD": "DASHBOARD",
        "PROFILE_ASSESSMENT": "PROFILE",
        "PROFILE_DATA_CAPTURE": "PROFILE",
        "ACCOUNT_SETUP_FORM": "ACCOUNT_DETAILS",
        "JOINT_OWNER_FORM": "ACCOUNT_DETAILS",
        "BENEFICIARY_CAPTURE": "ACCOUNT_DETAILS",
        "RISK_ASSESSMENT_FORM": "RISK_PROFILE",
        "PRODUCT_FEATURES_FORM": "FEATURES",
        "APPLICATION_SUMMARY": "SUMMARY",
        "DRAFT_CONFIRMATION": "SUMMARY",
    }

    stage_definitions = [
        ("ACCOUNT_DETAILS", "Account Details", "Select product, registration and account ownership details."),
        ("PROFILE", "Client Profile", "Review existing client information and complete missing mandatory details."),
        ("RISK_PROFILE", "Risk Profile", "Review objectives, time horizon, liquidity and risk tolerance."),
        ("FEATURES", "Features", "Review product-specific elections and preferences."),
        ("SUMMARY", "Summary", "Review the complete application before explicit draft approval."),
    ]
    stages = [
        {"id": section_id, "label": label, "status": assessment["statuses"][section_id]}
        for section_id, label, _ in stage_definitions
    ]
    completed_count = sum(1 for stage in stages if stage["status"] == "COMPLETED")
    return {
        "stages": stages,
        "currentStage": current_by_widget.get(widget_id),
        "completedCount": completed_count,
        "totalCount": len(stages),
        "overallStatus": "COMPLETED" if completed_count == len(stages) else "IN_PROGRESS",
        "sections": [
            {
                "id": section_id,
                "label": label,
                "status": assessment["statuses"][section_id],
                "description": description,
            }
            for section_id, label, description in stage_definitions
        ],
        "executionPlan": build_execution_plan(state),
        "applicationSummary": {
            "clientName": state.get("client_profile", {}).get("displayName", ""),
            "clientId": str(state.get("client_id", "")),
            "productType": str(state.get("product_type") or state.get("account_type") or ""),
            "ownership": str(state.get("ownership", "")),
            "accountNickname": str(state.get("account_nickname", "")),
            "marginOption": str(state.get("margin_option", "NONE")),
        },
    }


def build_application_review_sections(state: AccountOpeningState) -> list[dict[str, Any]]:
    """Project the authoritative domain assessment into read-only review sections."""
    profile = state.get("client_profile", {})
    profile_assessment = state.get("profile_assessment", {})
    ownership = str(state.get("ownership", "INDIVIDUAL")).upper()
    product_type = str(state.get("product_type") or state.get("account_type") or "").upper()
    risk = state.get("risk_assessment", {})
    features = state.get("product_features", {})
    domain_assessment = assess_application(state)
    missing_by_section = domain_assessment["missing_fields"]
    sections: list[dict[str, Any]] = []

    def field(
        label: str,
        value: Any,
        required: bool = False,
        domain_key: str | None = None,
        section_id: str | None = None,
    ) -> dict[str, Any]:
        present = value is not None and value != "" and value != []
        if isinstance(value, list):
            display = ", ".join(str(item) for item in value) if value else "Not provided"
        else:
            display = str(value) if present else "Not provided"
        missing = (
            domain_key in missing_by_section.get(section_id, [])
            if required and domain_key and section_id
            else required and not present
        )
        return {
            "label": label,
            "value": display,
            "required": required,
            "missing": missing,
        }

    account_fields = [
        field("Product type", product_type, True, "productType", "ACCOUNT_DETAILS"),
        field("Registration type", ownership, True, "registrationType", "ACCOUNT_DETAILS"),
        field("Account nickname", state.get("account_nickname") or "Brokerage 1", True,
              "accountNickname", "ACCOUNT_DETAILS"),
        field("Margin option", state.get("margin_option", "NONE")),
    ]
    if ownership in {"JOINT", "JOINT_TOD"}:
        account_fields.extend([
            field("Joint owner full name", state.get("joint_owner_name"), True,
                  "jointOwnerName", "ACCOUNT_DETAILS"),
            field("Joint owner tax residency", state.get("joint_owner_tax_residency"), True,
                  "jointOwnerTaxResidency", "ACCOUNT_DETAILS"),
        ])
    beneficiary = state.get("beneficiary_data", {})
    account_fields.extend([
        field("Beneficiary full name", beneficiary.get("beneficiaryFullName")),
        field("Beneficiary relationship", beneficiary.get("beneficiaryRelationship")),
        field("Beneficiary date of birth", beneficiary.get("beneficiaryDateOfBirth")),
    ])
    sections.append({
        "id": "ACCOUNT_DETAILS",
        "label": "Account Details",
        "status": domain_assessment["statuses"]["ACCOUNT_DETAILS"],
        "fields": account_fields,
    })

    profile_fields: list[dict[str, Any]] = [
        field("Client name", profile.get("displayName")),
        field("Client ID", profile.get("clientId") or state.get("client_id"), True),
        field("KYC status", profile.get("kycStatus")),
    ]
    for group in profile_assessment.get("sections", []):
        for item in group.get("fields", []):
            profile_fields.append({
                "label": f"{group.get('name', 'Profile')} · {item.get('label', '')}",
                "value": item.get("value", "Not provided"),
                "required": bool(item.get("required")),
                "missing": bool(item.get("missing")),
            })
    sections.append({
        "id": "PROFILE",
        "label": "Client Profile",
        "status": domain_assessment["statuses"]["PROFILE"],
        "fields": profile_fields,
    })

    risk_fields = [
        field("Investment objectives", risk.get("investmentObjectives"), True,
              "investmentObjectives", "RISK_PROFILE"),
        field("Investment time horizon", risk.get("investmentTimeHorizon"), True,
              "investmentTimeHorizon", "RISK_PROFILE"),
        field("Liquidity needs", risk.get("liquidityNeeds"), True,
              "liquidityNeeds", "RISK_PROFILE"),
        field("Risk tolerance", risk.get("riskTolerance"), True,
              "riskTolerance", "RISK_PROFILE"),
    ]
    sections.append({
        "id": "RISK_PROFILE",
        "label": "Risk Assessment",
        "status": domain_assessment["statuses"]["RISK_PROFILE"],
        "fields": risk_fields,
    })

    feature_schema = (
        build_product_feature_requirements(product_type)
        if product_type in {"BROKERAGE", "CREDIT_FACILITY"}
        else {"fields": []}
    )
    feature_fields = [
        field(
            definition["label"],
            (
                features.get(definition["name"])
                if features.get(definition["name"]) not in (None, "")
                else definition.get("defaultValue")
            ),
            bool(definition.get("required")),
            definition["name"],
            "FEATURES",
        )
        for definition in feature_schema["fields"]
    ]
    sections.append({
        "id": "FEATURES",
        "label": "Product Features",
        "status": domain_assessment["statuses"]["FEATURES"],
        "fields": feature_fields,
    })
    return sections
