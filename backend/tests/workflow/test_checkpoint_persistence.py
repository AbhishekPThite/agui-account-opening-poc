"""Integration tests for LangGraph checkpoint persistence and thread resume."""

import asyncio
import json
import unittest

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver

from workflow.graph import build_graph


class CheckpointPersistenceTests(unittest.TestCase):
    def test_dashboard_navigation_resumes_from_persisted_thread_state(self):
        async def run():
            graph = build_graph(checkpointer_override=MemorySaver())
            config = {"configurable": {"thread_id": "checkpoint-resume-test"}}
            initial_state = {
                "messages": [HumanMessage(content=(
                    "POC_FORM_SUBMISSION:" + json.dumps({
                        "formId": "DASHBOARD_NAVIGATION",
                        "section": "DASHBOARD",
                    })
                ))],
                "client_id": "C12345",
                "product_type": "BROKERAGE",
                "account_type": "BROKERAGE",
                "ownership": "INDIVIDUAL",
                "client_profile": {"clientId": "C12345", "displayName": "Alex Morgan"},
                "profile_assessment": {"actionRequired": []},
                "risk_assessment": {},
                "ui": {},
            }

            first = await graph.ainvoke(initial_state, config=config)
            snapshot = await graph.aget_state(config)

            self.assertEqual(first["ui"]["widgetId"], "APPLICATION_DASHBOARD")
            self.assertEqual(snapshot.values["client_id"], "C12345")
            self.assertEqual(snapshot.values["client_profile"]["displayName"], "Alex Morgan")

            second = await graph.ainvoke({
                "messages": [HumanMessage(content=(
                    "POC_FORM_SUBMISSION:" + json.dumps({
                        "formId": "DASHBOARD_NAVIGATION",
                        "section": "RISK_PROFILE",
                    })
                ))],
            }, config=config)
            resumed = await graph.aget_state(config)

            self.assertEqual(second["ui"]["widgetId"], "RISK_ASSESSMENT_FORM")
            self.assertEqual(resumed.values["client_id"], "C12345")
            self.assertEqual(resumed.values["client_profile"]["displayName"], "Alex Morgan")
            self.assertEqual(resumed.values["ui"]["widgetId"], "RISK_ASSESSMENT_FORM")
            self.assertGreaterEqual(len(resumed.values["messages"]), 4)
            self.assertTrue(any(
                isinstance(message, AIMessage) for message in resumed.values["messages"]
            ))

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
