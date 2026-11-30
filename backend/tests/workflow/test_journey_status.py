import unittest

from workflow.nodes import prepare_application_dashboard, open_dashboard_section
from presentation.ui_projection import build_journey_status, build_application_review_sections


class JourneyStatusTests(unittest.TestCase):
    def test_profile_action_required_and_joint_owner_action_are_reflected(self):
        result = build_journey_status({
            "ui": {"widgetId": "JOINT_OWNER_FORM"},
            "profile_assessment": {"actionRequired": [{"field": "Personal details|email"}]},
            "account_setup_complete": True,
            "ownership": "JOINT",
            "joint_owner_name": "",
            "joint_owner_tax_residency": "",
        })
        statuses = {stage["id"]: stage["status"] for stage in result["stages"]}
        self.assertEqual(statuses["PROFILE"], "ACTION_REQUIRED")
        self.assertEqual(statuses["ACCOUNT_DETAILS"], "ACTION_REQUIRED")
        self.assertEqual(statuses["RISK_PROFILE"], "ACTION_REQUIRED")
        self.assertEqual(result["currentStage"], "ACCOUNT_DETAILS")

    def test_populated_profile_is_complete_without_separate_confirmation_click(self):
        result = build_journey_status({
            "ui": {"widgetId": "PROFILE_ASSESSMENT"},
            "profile_assessment": {
                "confirmationRequired": [{"field": "Personal details|email"}],
                "actionRequired": [],
            },
        })
        statuses = {stage["id"]: stage["status"] for stage in result["stages"]}
        self.assertEqual(statuses["PROFILE"], "COMPLETED")
        self.assertEqual(statuses["ACCOUNT_DETAILS"], "ACTION_REQUIRED")

    def test_completed_steps_and_current_summary_are_reported(self):
        state = {
            "ui": {"widgetId": "APPLICATION_SUMMARY"},
            "profile_assessment": {"actionRequired": []},
            "client_profile": {"investmentProfile": {"investmentObjectives": ["GROWTH"], "riskTolerance": "MODERATE"}},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "account_nickname": "Family Brokerage",
            "ownership": "JOINT",
            "joint_owner_name": "Jordan Morgan",
            "joint_owner_tax_residency": "US",
            "risk_assessment": {
                "investmentObjectives": ["GROWTH"],
                "investmentTimeHorizon": "5_TO_10_YEARS",
                "liquidityNeeds": "MEDIUM",
                "riskTolerance": "MODERATE",
            },
            "product_features": {},
        }
        result = build_journey_status(state)
        statuses = {stage["id"]: stage["status"] for stage in result["stages"]}
        self.assertEqual(statuses, {
            "PROFILE": "COMPLETED",
            "ACCOUNT_DETAILS": "COMPLETED",
            "RISK_PROFILE": "COMPLETED",
            "FEATURES": "COMPLETED",
            "SUMMARY": "ACTION_REQUIRED",
        })
        self.assertEqual(result["completedCount"], 4)
        self.assertEqual(result["totalCount"], 5)
        self.assertEqual(result["currentStage"], "SUMMARY")

    def test_chat_prefill_updates_next_action_without_completing_required_submission(self):
        result = build_journey_status({
            "ui": {"widgetId": "APPLICATION_DASHBOARD"},
            "client_id": "C12345",
            "client_profile": {"displayName": "Alex Morgan"},
            "profile_assessment": {"actionRequired": []},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "JOINT",
            "joint_owner_name": "Jordan Morgan",
            "joint_owner_tax_residency": "US",
            "joint_owner_capture_completed": False,
            "risk_assessment": {},
        })
        tasks = {task["id"]: task for task in result["executionPlan"]}
        self.assertEqual(tasks["CAPTURE_JOINT_OWNER"]["status"], "COMPLETED")
        self.assertIn("captured", tasks["CAPTURE_JOINT_OWNER"]["description"].lower())

    def test_joint_owner_name_without_tax_residency_requests_only_missing_detail(self):
        result = build_journey_status({
            "ui": {"widgetId": "APPLICATION_DASHBOARD"},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "JOINT",
            "joint_owner_name": "Abhishek",
            "joint_owner_tax_residency": "",
            "joint_owner_capture_completed": False,
        })
        task = next(item for item in result["executionPlan"] if item["id"] == "CAPTURE_JOINT_OWNER")
        self.assertEqual(task["title"], "Provide joint-owner tax residency")
        self.assertIn("application summary will consolidate", task["description"])

    def test_complete_risk_fields_override_stale_completion_flag_in_execution_plan(self):
        result = build_journey_status({
            "ui": {"widgetId": "APPLICATION_DASHBOARD"},
            "client_id": "C12345",
            "client_profile": {"displayName": "Alex Morgan"},
            "profile_assessment": {"actionRequired": []},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "INDIVIDUAL",
            "risk_assessment": {
                "investmentObjectives": ["GROWTH"],
                "investmentTimeHorizon": "5_TO_10_YEARS",
                "liquidityNeeds": "MEDIUM",
                "riskTolerance": "MODERATE",
            },
            "risk_assessment_completed": False,
        })
        tasks = {task["id"]: task for task in result["executionPlan"]}
        self.assertEqual(tasks["COMPLETE_RISK_ASSESSMENT"]["status"], "COMPLETED")
        self.assertEqual(tasks["COMPLETE_RISK_ASSESSMENT"]["title"], "Risk assessment captured")

    def test_chat_prefilled_risk_data_changes_next_action_to_review_and_submit(self):
        result = build_journey_status({
            "ui": {"widgetId": "APPLICATION_DASHBOARD"},
            "client_id": "C12345",
            "client_profile": {"displayName": "Alex Morgan"},
            "profile_assessment": {"actionRequired": []},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "INDIVIDUAL",
            "risk_assessment": {"investmentObjectives": ["GROWTH"]},
            "risk_assessment_completed": False,
        })
        task = next(item for item in result["executionPlan"] if item["id"] == "COMPLETE_RISK_ASSESSMENT")
        self.assertEqual(task["title"], "Review and submit risk assessment")
        self.assertEqual(task["status"], "ACTION_REQUIRED")

    def test_dashboard_exposes_section_level_action_statuses(self):
        state = {
            "client_id": "C12345",
            "product_type": "BROKERAGE",
            "ownership": "JOINT",
            "client_profile": {"displayName": "Alex Morgan", "kycStatus": "VALID"},
            "profile_assessment": {
                "confirmationRequired": [{"field": "Personal details|email"}],
                "actionRequired": [],
            },
            "account_nickname": "Brokerage 1",
            "account_setup_complete": False,
            "risk_assessment_completed": False,
            "product_features_completed": False,
            "ui": {},
        }
        result = prepare_application_dashboard(state)
        self.assertEqual(result["ui"]["widgetId"], "APPLICATION_DASHBOARD")
        sections = {item["id"]: item for item in result["ui"]["journeyStatus"]["sections"]}
        self.assertEqual(sections["PROFILE"]["status"], "COMPLETED")
        self.assertEqual(sections["ACCOUNT_DETAILS"]["status"], "ACTION_REQUIRED")
        self.assertEqual(sections["RISK_PROFILE"]["status"], "ACTION_REQUIRED")
        self.assertEqual(sections["FEATURES"]["status"], "COMPLETED")
        self.assertEqual(sections["SUMMARY"]["status"], "PENDING")

    def test_dashboard_section_navigation_opens_requested_section(self):
        state = {
            "requested_section": "RISK_PROFILE",
            "client_id": "C12345",
            "product_type": "BROKERAGE",
            "client_profile": {},
            "risk_assessment": {"riskTolerance": "MODERATE"},
        }
        result = open_dashboard_section(state)
        self.assertEqual(result["ui"]["widgetId"], "RISK_ASSESSMENT_FORM")
        self.assertEqual(
            next(field for field in result["ui"]["fields"] if field["name"] == "riskTolerance")["defaultValue"],
            "MODERATE",
        )

    def test_summary_preview_opens_with_missing_risk_requirements_without_approval(self):
        state = {
            "requested_section": "SUMMARY",
            "client_id": "C12345",
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "INDIVIDUAL",
            "client_profile": {"displayName": "Alex Morgan"},
            "profile_assessment": {"confirmationRequired": [], "actionRequired": []},
            "risk_assessment": {"investmentObjectives": ["GROWTH"]},
            "risk_assessment_completed": False,
            "ui": {},
        }
        result = open_dashboard_section(state)
        self.assertEqual(result["ui"]["widgetId"], "APPLICATION_SUMMARY")
        self.assertFalse(result["ui"].get("approvalRequired", False))
        self.assertIn("risk profile", result["ui"]["data"]["outstandingRequirements"][0].lower())
        self.assertIn("consolidated application summary preview", result["messages"][0].content.lower())

    def test_risk_status_does_not_use_values_from_client_profile(self):
        result = build_journey_status({
            "client_profile": {
                "investmentProfile": {
                    "investmentObjectives": ["GROWTH"],
                    "riskTolerance": "MODERATE",
                },
            },
            "product_type": "BROKERAGE",
            "account_nickname": "Brokerage 1",
            "risk_assessment": {},
        })
        statuses = {stage["id"]: stage["status"] for stage in result["stages"]}
        self.assertEqual(statuses["RISK_PROFILE"], "ACTION_REQUIRED")

    def test_final_review_groups_all_sections_for_accordion_display(self):
        sections = build_application_review_sections({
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
            "profile_assessment": {
                "sections": [{
                    "name": "Personal details",
                    "fields": [
                        {"name": "firstName", "label": "First name", "value": "Alex", "required": True, "missing": False},
                        {"name": "email", "label": "Email", "value": "Not provided", "required": True, "missing": True},
                    ],
                }],
            },
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "account_nickname": "Brokerage 1",
            "ownership": "INDIVIDUAL",
            "risk_assessment": {
                "investmentObjectives": ["GROWTH"],
                "investmentTimeHorizon": "5_TO_10_YEARS",
                "liquidityNeeds": "MEDIUM",
                "riskTolerance": "MODERATE",
            },
            "beneficiary_data": {},
            "product_features": {},
        })
        by_id = {section["id"]: section for section in sections}
        self.assertEqual(
            set(by_id),
            {"ACCOUNT_DETAILS", "PROFILE", "RISK_PROFILE", "FEATURES"},
        )
        self.assertEqual(by_id["PROFILE"]["status"], "ACTION_REQUIRED")
        self.assertTrue(any(field["missing"] for field in by_id["PROFILE"]["fields"]))
        self.assertEqual(by_id["FEATURES"]["status"], "COMPLETED")

    def test_draft_confirmation_completes_summary_stage(self):
        result = build_journey_status({
            "ui": {"widgetId": "DRAFT_CONFIRMATION"},
            "application": {"applicationId": "APP-123", "status": "DRAFT"},
            "profile_assessment": {"actionRequired": []},
            "client_profile": {"investmentProfile": {"investmentObjectives": ["GROWTH"], "riskTolerance": "MODERATE"}},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "account_nickname": "Brokerage 1",
            "ownership": "INDIVIDUAL",
            "risk_assessment": {
                "investmentObjectives": ["GROWTH"],
                "investmentTimeHorizon": "5_TO_10_YEARS",
                "liquidityNeeds": "MEDIUM",
                "riskTolerance": "MODERATE",
            },
        })
        self.assertEqual(result["overallStatus"], "COMPLETED")
        self.assertEqual(result["completedCount"], 5)


    def test_review_section_statuses_and_missing_flags_use_domain_assessment(self):
        state = {
            "product_type": "BROKERAGE",
            "ownership": "JOINT",
            "account_nickname": "Family Brokerage",
            "joint_owner_name": "",
            "joint_owner_tax_residency": "",
            "profile_assessment": {"actionRequired": []},
            "risk_assessment": {
                "investmentObjectives": ["GROWTH"],
                "investmentTimeHorizon": "5_TO_10_YEARS",
                "liquidityNeeds": "MEDIUM",
                "riskTolerance": "MODERATE",
            },
            "product_features": {},
        }
        journey = build_journey_status(state)
        review = build_application_review_sections(state)
        journey_statuses = {item["id"]: item["status"] for item in journey["sections"]}
        review_statuses = {item["id"]: item["status"] for item in review}

        self.assertEqual(review_statuses, {
            key: journey_statuses[key]
            for key in ("ACCOUNT_DETAILS", "PROFILE", "RISK_PROFILE", "FEATURES")
        })
        account_fields = {item["label"]: item for item in review[0]["fields"]}
        self.assertTrue(account_fields["Joint owner full name"]["missing"])
        self.assertTrue(account_fields["Joint owner tax residency"]["missing"])
        self.assertFalse(account_fields["Account nickname"]["missing"])
        risk_fields = {item["label"]: item for item in review[2]["fields"]}
        self.assertFalse(any(item["missing"] for item in risk_fields.values()))


    def test_execution_plan_projects_completed_and_advisor_action_tasks(self):
        result = build_journey_status({
            "ui": {"widgetId": "APPLICATION_DASHBOARD"},
            "client_id": "C12345",
            "client_profile": {"displayName": "Alex Morgan"},
            "profile_assessment": {"sections": [], "actionRequired": []},
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "JOINT",
            "margin_option": "MARGIN",
            "joint_owner_name": "Jordan Morgan",
            "joint_owner_tax_residency": "",
            "risk_assessment_completed": False,
        })
        tasks = {task["id"]: task for task in result["executionPlan"]}
        self.assertEqual(tasks["RETRIEVE_CLIENT_PROFILE"]["status"], "COMPLETED")
        self.assertEqual(tasks["CONFIGURE_ACCOUNT"]["status"], "ACTION_REQUIRED")
        self.assertIn("margin enabled", tasks["CONFIGURE_ACCOUNT"]["description"])
        self.assertEqual(tasks["ASSESS_CLIENT_PROFILE"]["status"], "COMPLETED")
        self.assertEqual(tasks["CAPTURE_JOINT_OWNER"]["status"], "ACTION_REQUIRED")
        self.assertEqual(tasks["COMPLETE_RISK_ASSESSMENT"]["status"], "ACTION_REQUIRED")
        self.assertEqual(tasks["PREPARE_APPLICATION_SUMMARY"]["status"], "PENDING")

    def test_joint_owner_task_opens_joint_owner_form_when_account_was_configured_from_prompt(self):
        result = open_dashboard_section({
            "requested_section": "ACCOUNT_DETAILS",
            "product_type": "BROKERAGE",
            "ownership": "JOINT",
            "joint_owner_name": "Jordan Morgan",
            "joint_owner_tax_residency": "",
            "account_setup_complete": False,
        })
        self.assertEqual(result["ui"]["widgetId"], "JOINT_OWNER_FORM")

    def test_joint_owner_navigation_uses_captured_fields_not_stale_flag(self):
        result = open_dashboard_section({
            "requested_section": "ACCOUNT_DETAILS",
            "product_type": "BROKERAGE",
            "account_type": "BROKERAGE",
            "ownership": "JOINT",
            "joint_owner_name": "Jordan Morgan",
            "joint_owner_tax_residency": "Singapore",
            "joint_owner_capture_completed": False,
            "account_setup_complete": False,
        })
        self.assertNotEqual(result["ui"]["widgetId"], "JOINT_OWNER_FORM")


    def test_journey_status_includes_persistent_application_summary(self):
        result = build_journey_status({
            "client_id": "C12345",
            "client_profile": {"displayName": "Alex Morgan"},
            "product_type": "BROKERAGE",
            "ownership": "JOINT",
            "account_nickname": "Family Brokerage",
            "margin_option": "MARGIN",
        })
        self.assertEqual(result["applicationSummary"], {
            "clientName": "Alex Morgan",
            "clientId": "C12345",
            "productType": "BROKERAGE",
            "ownership": "JOINT",
            "accountNickname": "Family Brokerage",
            "marginOption": "MARGIN",
        })

    def test_joint_owner_data_is_complete_when_both_details_are_captured(self):
        state = {
            "ownership": "JOINT",
            "product_type": "BROKERAGE",
            "joint_owner_name": "Jordan Morgan",
            "joint_owner_tax_residency": "Singapore",
            "joint_owner_capture_completed": True,
        }
        tasks = {
            task["id"]: task
            for task in build_journey_status(state)["executionPlan"]
        }
        self.assertEqual(tasks["CAPTURE_JOINT_OWNER"]["status"], "COMPLETED")
        self.assertIn("captured", tasks["CAPTURE_JOINT_OWNER"]["description"].lower())


if __name__ == "__main__":
    unittest.main()
