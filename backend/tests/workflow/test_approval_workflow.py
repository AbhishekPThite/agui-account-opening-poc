"""End-to-end approval interrupt/resume tests for the LangGraph workflow."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from workflow.graph import build_graph


def complete_application_state():
    return {
        "client_id": "C12345",
        "client_profile": {
            "clientId": "C12345",
            "displayName": "Alex Morgan",
            "kycStatus": "VALID",
            "investmentProfile": {
                "investmentObjectives": ["GROWTH"],
                "riskTolerance": "MODERATE",
            },
        },
        "profile_assessment": {"confirmationRequired": [], "actionRequired": []},
        "product_type": "BROKERAGE",
        "account_type": "BROKERAGE",
        "ownership": "INDIVIDUAL",
        "account_nickname": "Brokerage 1",
        "margin_option": "NONE",
        "risk_assessment": {
            "investmentObjectives": ["GROWTH"],
            "investmentTimeHorizon": "5_TO_10_YEARS",
            "liquidityNeeds": "MEDIUM",
            "riskTolerance": "MODERATE",
        },
        "product_features": {},
        "ui": {},
    }


def summary_navigation_message():
    return HumanMessage(content="POC_FORM_SUBMISSION:" + json.dumps({
        "formId": "DASHBOARD_NAVIGATION",
        "section": "SUMMARY",
    }))


class ApprovalWorkflowTests(unittest.TestCase):
    def test_approval_interrupt_resumes_and_creates_exactly_one_draft(self):
        async def run():
            draft_api = AsyncMock()
            draft_api.mode = "mock"
            draft_api.create_draft.return_value = {
                "applicationId": "APP-123",
                "status": "DRAFT",
                "clientId": "C12345",
            }
            graph = build_graph(
                checkpointer_override=MemorySaver(),
                draft_api=draft_api,
            )
            config = {"configurable": {"thread_id": "approval-resume-approve"}}

            await graph.ainvoke({
                **complete_application_state(),
                "messages": [summary_navigation_message()],
            }, config=config)

            pending = await graph.aget_state(config)
            self.assertEqual(pending.values["approval_status"], "PENDING")
            self.assertTrue(pending.values["approval_requested"])
            self.assertTrue(pending.values["draft_idempotency_key"])
            self.assertTrue(pending.interrupts)

            result = await graph.ainvoke(
                Command(resume={"action": "APPROVE", "approved": True}),
                config=config,
            )

            self.assertEqual(result["ui"]["widgetId"], "DRAFT_CONFIRMATION")
            self.assertEqual(result["application"]["applicationId"], "APP-123")
            self.assertEqual(draft_api.create_draft.await_count, 1)
            _, idempotency_key = draft_api.create_draft.await_args.args
            self.assertEqual(idempotency_key, pending.values["draft_idempotency_key"])

        asyncio.run(run())

    def test_rejection_resumes_without_calling_draft_api(self):
        async def run():
            draft_api = AsyncMock()
            graph = build_graph(
                checkpointer_override=MemorySaver(),
                draft_api=draft_api,
            )
            config = {"configurable": {"thread_id": "approval-resume-reject"}}

            await graph.ainvoke({
                **complete_application_state(),
                "messages": [summary_navigation_message()],
            }, config=config)

            result = await graph.ainvoke(
                Command(resume={"action": "REJECT", "approved": False}),
                config=config,
            )

            self.assertEqual(result["ui"]["widgetId"], "INFORMATION_ALERT")
            self.assertEqual(result["approval_status"], "REJECTED")
            draft_api.create_draft.assert_not_awaited()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
