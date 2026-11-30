"""Request extraction orchestration for the account-opening graph.

This module selects the appropriate extraction strategy for the active UI step.
It does not validate or mutate workflow state; those responsibilities remain
with the graph/domain layer.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from domain.requirements import build_product_feature_requirements
from workflow.state import AccountOpeningState


Extractor = Callable[..., Awaitable[dict[str, Any]]]
QuestionAnswerer = Callable[..., Awaitable[str]]


def _extract_joint_owner_fallback(text: str) -> dict[str, str]:
    """Capture explicit joint-owner facts when the model misses a simple phrase.

    A country introduced by "from" is retained as location context only; it is
    not treated as tax residency unless the user explicitly says so.
    """
    import re

    result: dict[str, str] = {}
    name_patterns = (
        r"(?P<name>[A-Za-z][A-Za-z .'-]+?)\s+(?:is|will be)\s+(?:the\s+)?joint owner\b",
        r"\bjoint owner(?:'s)?(?: full name)?\s*(?:is|:|-)\s*(?P<name>[A-Za-z][A-Za-z .'-]+?)(?:[.;,]|$)",
    )
    for pattern in name_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            name = match.group("name").strip(" .,-")
            name = re.sub(r"\s+from\s+[A-Za-z][A-Za-z .'-]*$", "", name, flags=re.IGNORECASE).strip()
            if name:
                result["jointOwnerName"] = name
                break

    residency = re.search(
        r"\b(?:tax resident in|tax resident of|tax residency(?: is|:)?|tax residence(?: is|:)?)\s+(?P<country>[A-Za-z][A-Za-z .'-]*?)(?:[.;,]|$)",
        text,
        re.IGNORECASE,
    )
    if residency:
        result["jointOwnerTaxResidency"] = residency.group("country").strip(" .,-")
    return result


async def extract_request_data(
    text: str,
    state: AccountOpeningState,
    *,
    model_enabled: bool,
    extract_account_request_fn: Extractor,
    extract_risk_assessment_fn: Extractor,
    extract_product_features_fn: Extractor,
    extract_active_form_fields_fn: Extractor,
    answer_journey_question_fn: QuestionAnswerer,
) -> tuple[dict[str, Any], str]:
    """Choose an extractor from the active widget and optionally answer a question."""
    extracted: dict[str, Any] = {}
    assistant_answer = ""
    active_ui = state.get("ui", {})
    active_widget = str(active_ui.get("widgetId", ""))

    if active_widget == "RISK_ASSESSMENT_FORM":
        extracted = await extract_risk_assessment_fn(text) if model_enabled else {}
    elif active_widget == "PRODUCT_FEATURES_FORM":
        active_product = str(state.get("product_type", state.get("account_type", ""))).upper()
        product_schema = build_product_feature_requirements(active_product)
        extracted = await extract_product_features_fn(
            text,
            product_type=active_product,
            field_definitions=product_schema["fields"],
        ) if model_enabled else {}
    elif active_widget in {
        "ACCOUNT_SETUP_FORM", "JOINT_OWNER_FORM", "BENEFICIARY_CAPTURE", "PROFILE_DATA_CAPTURE"
    }:
        extracted = await extract_active_form_fields_fn(
            text,
            widget_title=str(active_ui.get("title", "Account opening")),
            field_definitions=active_ui.get("fields", []),
        ) if model_enabled else {}
        if active_widget == "JOINT_OWNER_FORM":
            # Deterministic fallback for simple name/residency statements. Keep
            # model-extracted values authoritative when they are non-empty.
            fallback = _extract_joint_owner_fallback(text)
            extracted = {**fallback, **{
                key: value for key, value in extracted.items()
                if value is not None and str(value).strip()
            }}
    elif active_widget == "PROFILE_ASSESSMENT":
        extracted = {}
    elif active_widget in {"", "APPLICATION_DASHBOARD"}:
        # The initial objective and dashboard conversation can both prefill
        # explicitly stated account, risk and product information.
        extracted = await extract_account_request_fn(text) if model_enabled else {}
        if model_enabled:
            active_product = str(
                extracted.get("account_type") or extracted.get("productType")
                or state.get("product_type") or state.get("account_type") or ""
            ).upper()
            extracted.update(await extract_risk_assessment_fn(text))
            if active_product in {"BROKERAGE", "CREDIT_FACILITY"}:
                active_schema = build_product_feature_requirements(active_product)
                extracted.update(await extract_product_features_fn(
                    text,
                    product_type=active_product,
                    field_definitions=active_schema["fields"],
                ))
            active_ownership = str(
                extracted.get("ownership") or state.get("ownership") or ""
            ).upper()
            if active_ownership in {"JOINT", "JOINT_TOD"}:
                fallback = _extract_joint_owner_fallback(text)
                extracted.update({
                    key: value for key, value in fallback.items()
                    if not extracted.get(key) and value
                })
    else:
        extracted = {}

    if not any(str(value).strip() for value in extracted.values()):
        assistant_answer = await answer_journey_question_fn(
            text,
            widget_title=str(active_ui.get("title", "Account opening")),
            widget_description=str(active_ui.get("description", "")),
            field_definitions=active_ui.get("fields", []),
            product_type=str(state.get("product_type", state.get("account_type", ""))),
        )

    return extracted, assistant_answer
