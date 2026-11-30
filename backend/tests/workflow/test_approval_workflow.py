"""End-to-end approval interrupt/resume tests for the LangGraph workflow."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from workflow.graph import build_graph
from integrations.java.enterprise_api import JavaExperienceApi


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


    def test_edit_revalidates_and_opens_a_new_review_before_approval(self):
        async def run():
            api = JavaExperienceApi()
            graph = build_graph(
                checkpointer_override=MemorySaver(),
                client_api=api,
                draft_api=api,
            )
            config = {"configurable": {"thread_id": "approval-resume-edit"}}

            await graph.ainvoke({
                **complete_application_state(),
                "messages": [summary_navigation_message()],
            }, config=config)
            first_review = await graph.aget_state(config)
            old_key = first_review.values["draft_idempotency_key"]
            old_revision = first_review.values["review_revision"]

            with patch("workflow.nodes.model", None):
                edited = await graph.ainvoke(
                    Command(resume={
                        "action": "EDIT",
                        "message": "Change the account nickname to Long Term Savings.",
                    }),
                    config=config,
                )
            revised_review = await graph.aget_state(config)

            self.assertEqual(edited["ui"]["widgetId"], "APPLICATION_SUMMARY")
            self.assertEqual(edited["ui"]["data"]["accountNickname"], "Long Term Savings")
            self.assertEqual(revised_review.values["approval_status"], "PENDING")
            self.assertTrue(revised_review.values["approval_requested"])
            self.assertEqual(revised_review.values["review_action"], "")
            self.assertEqual(revised_review.values["review_revision"], old_revision + 1)
            self.assertNotEqual(revised_review.values["draft_idempotency_key"], old_key)
            self.assertTrue(revised_review.interrupts)

            final = await graph.ainvoke(
                Command(resume={"action": "APPROVE", "approved": True}),
                config=config,
            )
            self.assertEqual(final["ui"]["widgetId"], "DRAFT_CONFIRMATION")
            self.assertEqual(final["application"]["status"], "DRAFT")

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


    def test_transient_draft_api_failure_can_retry_from_checkpoint_with_same_key(self):
        async def run():
            draft_api = AsyncMock()
            draft_api.mode = "mock"
            draft_api.create_draft.side_effect = [
                RuntimeError("temporary Draft API outage"),
                {
                    "applicationId": "APP-RETRY-123",
                    "status": "DRAFT",
                    "clientId": "C12345",
                },
            ]
            graph = build_graph(
                checkpointer_override=MemorySaver(),
                draft_api=draft_api,
            )
            config = {"configurable": {"thread_id": "approval-draft-api-retry"}}

            await graph.ainvoke({
                **complete_application_state(),
                "messages": [summary_navigation_message()],
            }, config=config)
            pending = await graph.aget_state(config)
            review_key = pending.values["draft_idempotency_key"]

            with self.assertRaisesRegex(RuntimeError, "temporary Draft API outage"):
                await graph.ainvoke(
                    Command(resume={"action": "APPROVE", "approved": True}),
                    config=config,
                )

            failed = await graph.aget_state(config)
            self.assertEqual(failed.values["approval_status"], "APPROVED")
            self.assertEqual(failed.values["draft_idempotency_key"], review_key)

            # Resume the failed graph execution from its checkpoint. Approval
            # is already durable; retry must not ask for another advisor decision.
            result = await graph.ainvoke(None, config=config)

            self.assertEqual(result["ui"]["widgetId"], "DRAFT_CONFIRMATION")
            self.assertEqual(result["application"]["applicationId"], "APP-RETRY-123")
            self.assertEqual(draft_api.create_draft.await_count, 2)
            keys = [call.args[1] for call in draft_api.create_draft.await_args_list]
            self.assertEqual(keys, [review_key, review_key])

        asyncio.run(run())



if __name__ == "__main__":
    unittest.main()
