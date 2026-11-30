"""Regression tests for explicit approval and draft-creation safeguards."""

import asyncio
import unittest
from unittest.mock import AsyncMock

from workflow.nodes import create_draft


class ApprovalSafeguardTests(unittest.TestCase):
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
