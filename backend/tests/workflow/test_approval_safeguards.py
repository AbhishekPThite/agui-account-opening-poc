"""Regression tests for explicit approval and draft-creation safeguards."""

import asyncio
import unittest
from unittest.mock import AsyncMock

from unittest.mock import patch

from workflow.nodes import apply_review_edit, create_draft


class ApprovalSafeguardTests(unittest.TestCase):

    def test_review_edit_supports_account_nickname_and_invalidates_old_review(self):
        state = {
            "approval_status": "PENDING",
            "draft_idempotency_key": "old-review-key",
            "review_revision": 2,
            "account_nickname": "Brokerage 1",
        }
        with patch("workflow.nodes.model", None):
            result = asyncio.run(apply_review_edit(
                state,
                {"action": "EDIT", "message": "Change the account nickname to Long Term Savings."},
            ))

        self.assertEqual(result["account_nickname"], "Long Term Savings")
        self.assertEqual(result["approval_status"], "PENDING")
        self.assertEqual(result["review_action"], "EDIT")
        self.assertEqual(result["draft_idempotency_key"], "")
        self.assertEqual(result["application"], {})
        self.assertEqual(result["requested_section"], "SUMMARY")

    def test_review_edit_supports_margin_option_and_synchronizes_product(self):
        state = {
            "approval_status": "PENDING",
            "draft_idempotency_key": "old-review-key",
            "account_type": "BROKERAGE",
            "product_type": "BROKERAGE",
            "margin_option": "NONE",
        }
        with patch("workflow.nodes.model", None):
            result = asyncio.run(apply_review_edit(
                state,
                {"action": "EDIT", "message": "Change margin option to MARGIN."},
            ))

        self.assertEqual(result["margin_option"], "MARGIN")
        self.assertEqual(result["draft_idempotency_key"], "")

    def test_review_edit_keeps_product_type_aligned_with_account_type(self):
        state = {
            "approval_status": "PENDING",
            "draft_idempotency_key": "old-review-key",
            "account_type": "BROKERAGE",
            "product_type": "BROKERAGE",
        }
        with patch("workflow.nodes.model", None):
            result = asyncio.run(apply_review_edit(
                state,
                {"action": "EDIT", "message": "Change account type to CREDIT_FACILITY."},
            ))

        self.assertEqual(result["account_type"], "CREDIT_FACILITY")
        self.assertEqual(result["product_type"], "CREDIT_FACILITY")
        self.assertEqual(result["draft_idempotency_key"], "")

    def test_draft_creation_is_blocked_without_explicit_approval(self):
        draft_api = AsyncMock()
        state = {
            "approval_status": "PENDING",
            "draft_idempotency_key": "review-key",
            "client_id": "C12345",
            "account_type": "BROKERAGE",
            "ownership": "INDIVIDUAL",
        }

        with self.assertRaisesRegex(ValueError, "explicit application approval"):
            asyncio.run(create_draft(state, draft_api))

        draft_api.create_draft.assert_not_awaited()

    def test_draft_creation_is_blocked_without_idempotency_key(self):
        draft_api = AsyncMock()
        state = {
            "approval_status": "APPROVED",
            "client_id": "C12345",
            "account_type": "BROKERAGE",
            "ownership": "INDIVIDUAL",
        }

        with self.assertRaisesRegex(ValueError, "idempotency key is missing"):
            asyncio.run(create_draft(state, draft_api))

        draft_api.create_draft.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
