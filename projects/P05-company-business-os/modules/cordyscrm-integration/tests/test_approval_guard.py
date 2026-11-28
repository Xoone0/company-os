"""Synthetic regression tests for CRM approval payload integrity and unique-name reuse.

Directly encodes the FNOS 2026-11-28 CRM approval incident:
- Two rejections caused by submitted payload drifting from approved payload
- One update succeeding after re-approval with aligned payloads
- One create review finding exactly one existing customer with the exact name
  and reusing that record instead of creating a duplicate
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import CustomerPage, CustomerSummary
from adapters.crm_adapter import SOURCE_SYNTHETIC_FIXTURE
from approval_guard import (
    ApprovalIntegrityError,
    batch_verify_approvals,
    verify_approval_before_execution,
)


class ApprovalGuardRegressionTests(unittest.TestCase):
    def setUp(self):
        self.existing = CustomerPage(
            items=[
                CustomerSummary(id="CRM-FAKE-01", name="模拟医院甲"),
                CustomerSummary(id="CRM-FAKE-02", name="模拟学校乙"),
                CustomerSummary(id="CRM-FAKE-DUP-1", name="模拟重名园区"),
                CustomerSummary(id="CRM-FAKE-DUP-2", name="模拟重名园区"),
            ],
            total=4,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )

    def test_01_fnos_incident_batch_mismatch_reapproval_and_unique_reuse(self):
        # Round 1: Two requests in a batch have submitted != approved -> both rejected!
        batch_round_1 = [
            {
                "action": "update",
                "target_customer_id": "CRM-FAKE-02",
                "submitted": {"id": "CRM-FAKE-02", "name": "模拟学校乙（新名）"},
                "approved": {"id": "CRM-FAKE-02", "name": "模拟学校乙（旧审批名）"},
            },
            {
                "action": "create",
                "submitted": {"name": "模拟医院甲"},
                "approved": {"name": "模拟医院甲（笔误）"},
            },
        ]
        res_r1 = batch_verify_approvals(batch_round_1, existing_customers=self.existing)
        self.assertEqual(res_r1[0].decision, "REJECT_MISMATCH")
        self.assertEqual(res_r1[0].mismatched_fields, ("name",))
        self.assertEqual(res_r1[1].decision, "REJECT_MISMATCH")
        self.assertEqual(res_r1[1].mismatched_fields, ("name",))

        # Round 2:
        # - Update re-approved with exact matching payload -> EXECUTE
        # - Create re-approved with exact correct name matching single existing CRM-FAKE-01 -> REUSE_EXISTING
        batch_round_2 = [
            {
                "action": "update",
                "target_customer_id": "CRM-FAKE-02",
                "submitted": {"id": "CRM-FAKE-02", "name": "模拟学校乙（新名）"},
                "approved": {"id": "CRM-FAKE-02", "name": "模拟学校乙（新名）"},
            },
            {
                "action": "create",
                "submitted": {"name": "  模拟医院甲  "},
                "approved": {"name": "模拟医院甲"},
            },
        ]
        res_r2 = batch_verify_approvals(batch_round_2, existing_customers=self.existing)
        self.assertEqual(res_r2[0].decision, "EXECUTE")
        self.assertEqual(res_r2[0].target_customer_id, "CRM-FAKE-02")
        self.assertEqual(res_r2[1].decision, "REUSE_EXISTING")
        self.assertEqual(res_r2[1].matched_existing_id, "CRM-FAKE-01")

    def test_02_create_new_unique_name_executes_and_ambiguous_multi_match_fails_closed(self):
        fresh = verify_approval_before_execution(
            {"name": "模拟全新企业丙"},
            {"name": "模拟全新企业丙"},
            action="create",
            existing_customers=self.existing,
        )
        self.assertEqual(fresh.decision, "EXECUTE")
        self.assertIsNone(fresh.matched_existing_id)

        ambiguous = verify_approval_before_execution(
            {"name": "模拟重名园区"},
            {"name": "模拟重名园区"},
            action="create",
            existing_customers=self.existing,
        )
        self.assertEqual(ambiguous.decision, "MANUAL_REVIEW_AMBIGUOUS")
        self.assertIsNone(ambiguous.matched_existing_id)

        blank_name = verify_approval_before_execution(
            {"name": "   "},
            {"name": ""},
            action="create",
            existing_customers=self.existing,
        )
        self.assertEqual(blank_name.decision, "MANUAL_REVIEW_AMBIGUOUS")

    def test_03_update_rejects_target_id_mismatch_and_extra_unapproved_fields(self):
        wrong_target = verify_approval_before_execution(
            {"id": "CRM-FAKE-01", "name": "模拟医院甲"},
            {"id": "CRM-FAKE-01", "name": "模拟医院甲"},
            action="update",
            target_customer_id="CRM-FAKE-02",
        )
        self.assertEqual(wrong_target.decision, "REJECT_MISMATCH")
        self.assertEqual(wrong_target.mismatched_fields, ("id",))

        extra_field = verify_approval_before_execution(
            {"id": "CRM-FAKE-02", "name": "模拟学校乙", "owner": "unapproved_role"},
            {"id": "CRM-FAKE-02", "name": "模拟学校乙"},
            action="update",
            target_customer_id="CRM-FAKE-02",
        )
        self.assertEqual(extra_field.decision, "REJECT_MISMATCH")
        self.assertEqual(extra_field.mismatched_fields, ("owner",))

    def test_04_metadata_underscore_keys_ignored_and_inputs_never_mutated(self):
        sub = {"_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0", "name": "模拟全新企业丁"}
        app = {"name": "模拟全新企业丁"}
        sub_copy, app_copy = copy.deepcopy(sub), copy.deepcopy(app)
        res = verify_approval_before_execution(
            sub, app, action="create", existing_customers=self.existing
        )
        self.assertEqual(res.decision, "EXECUTE")
        self.assertEqual(sub, sub_copy)
        self.assertEqual(app, app_copy)

    def test_05_structural_validation_errors(self):
        with self.assertRaises(ApprovalIntegrityError):
            verify_approval_before_execution({}, {}, action="delete")
        with self.assertRaises(ApprovalIntegrityError):
            verify_approval_before_execution({}, {}, action="update")
        with self.assertRaises(ApprovalIntegrityError):
            verify_approval_before_execution("not-dict", {}, action="create", existing_customers=self.existing)  # type: ignore[arg-type]
        with self.assertRaises(ApprovalIntegrityError):
            verify_approval_before_execution({}, {}, action="create", existing_customers="bad")  # type: ignore[arg-type]
        with self.assertRaises(ApprovalIntegrityError):
            batch_verify_approvals([{"action": "create", "submitted": {}}], existing_customers=self.existing)

    def test_06_update_requires_target_id_binding_and_distinguishes_absent_from_null(self):
        # Update without 'id' in approved payload is NOT bound to target customer -> REJECT_MISMATCH!
        unbound = verify_approval_before_execution(
            {"name": "模拟学校乙"},
            {"name": "模拟学校乙"},
            action="update",
            target_customer_id="CRM-FAKE-02",
        )
        self.assertEqual(unbound.decision, "REJECT_MISMATCH")
        self.assertEqual(unbound.mismatched_fields, ("id",))
        self.assertIn("缺少目标客户 id", unbound.reason)

        # Blank, null, or non-string 'id' in approved payload -> REJECT_MISMATCH!
        for bad_id in (None, "   ", 1002):
            with self.subTest(bad_id=bad_id):
                res = verify_approval_before_execution(
                    {"id": bad_id, "name": "模拟学校乙"},
                    {"id": bad_id, "name": "模拟学校乙"},
                    action="update",
                    target_customer_id="CRM-FAKE-02",
                )
                self.assertEqual(res.decision, "REJECT_MISMATCH")
                self.assertEqual(res.mismatched_fields, ("id",))

        # When complete existing_customers is provided, updating a non-existent customer fails closed
        missing_target = verify_approval_before_execution(
            {"id": "CRM-NOT-FOUND", "name": "模拟未知"},
            {"id": "CRM-NOT-FOUND", "name": "模拟未知"},
            action="update",
            target_customer_id="CRM-NOT-FOUND",
            existing_customers=self.existing,
        )
        self.assertEqual(missing_target.decision, "MANUAL_REVIEW_AMBIGUOUS")

        # Explicitly submitted null/blank clear field absent from approved payload -> REJECT_MISMATCH!
        unapproved_clear = verify_approval_before_execution(
            {"id": "CRM-FAKE-02", "name": "模拟学校乙", "owner": None},
            {"id": "CRM-FAKE-02", "name": "模拟学校乙"},
            action="update",
            target_customer_id="CRM-FAKE-02",
        )
        self.assertEqual(unapproved_clear.decision, "REJECT_MISMATCH")
        self.assertEqual(unapproved_clear.mismatched_fields, ("owner",))

        # Reverse: approved has explicit null clear, submitted omits field -> REJECT_MISMATCH!
        omitted_clear = verify_approval_before_execution(
            {"id": "CRM-FAKE-02", "name": "模拟学校乙"},
            {"id": "CRM-FAKE-02", "name": "模拟学校乙", "owner": None},
            action="update",
            target_customer_id="CRM-FAKE-02",
        )
        self.assertEqual(omitted_clear.decision, "REJECT_MISMATCH")
        self.assertEqual(omitted_clear.mismatched_fields, ("owner",))

        # Bool vs int must not compare equal (True != 1)
        bool_vs_int = verify_approval_before_execution(
            {"id": "CRM-FAKE-02", "name": "模拟学校乙", "vip": True},
            {"id": "CRM-FAKE-02", "name": "模拟学校乙", "vip": 1},
            action="update",
            target_customer_id="CRM-FAKE-02",
        )
        self.assertEqual(bool_vs_int.decision, "REJECT_MISMATCH")
        self.assertEqual(bool_vs_int.mismatched_fields, ("vip",))

    def test_07_create_requires_complete_customer_page_for_deduplication(self):
        # Omitting existing_customers on create fails closed!
        with self.assertRaisesRegex(ApprovalIntegrityError, "complete CustomerPage"):
            verify_approval_before_execution(
                {"name": "模拟全新企业丙"},
                {"name": "模拟全新企业丙"},
                action="create",
                existing_customers=None,
            )

        # Partial page (1 of 2) MUST be rejected before deciding REUSE_EXISTING or EXECUTE!
        partial_page = CustomerPage(
            items=[CustomerSummary(id="CRM-FAKE-01", name="模拟医院甲")],
            total=2,
            current=1,
            page_size=1,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        with self.assertRaisesRegex(ApprovalIntegrityError, "incomplete"):
            verify_approval_before_execution(
                {"name": "模拟医院甲"},
                {"name": "模拟医院甲"},
                action="create",
                existing_customers=partial_page,
            )

        # Page current != 1 rejected even if len(items) == total
        page_two = CustomerPage(
            items=[CustomerSummary(id="CRM-FAKE-01", name="模拟医院甲")],
            total=1,
            current=2,
            page_size=1,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        with self.assertRaisesRegex(ApprovalIntegrityError, "partial page"):
            verify_approval_before_execution(
                {"name": "模拟全新企业丙"},
                {"name": "模拟全新企业丙"},
                action="create",
                existing_customers=page_two,
            )

        # Bare list without total completeness proof rejected
        with self.assertRaisesRegex(ApprovalIntegrityError, "complete CustomerPage"):
            verify_approval_before_execution(
                {"name": "模拟全新企业丙"},
                {"name": "模拟全新企业丙"},
                action="create",
                existing_customers=[CustomerSummary(id="CRM-FAKE-01", name="模拟医院甲")],  # type: ignore[arg-type]
            )

        # Duplicate customer IDs inside existing_customers rejected
        dup_ids_page = CustomerPage(
            items=[
                CustomerSummary(id="CRM-FAKE-01", name="模拟医院甲"),
                CustomerSummary(id="CRM-FAKE-01", name="模拟医院甲"),
            ],
            total=2,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        with self.assertRaisesRegex(ApprovalIntegrityError, "duplicate customer id"):
            verify_approval_before_execution(
                {"name": "模拟全新企业丙"},
                {"name": "模拟全新企业丙"},
                action="create",
                existing_customers=dup_ids_page,
            )

        # Genuinely empty complete CustomerPage (0 of 0) allows create
        empty_complete = CustomerPage(items=[], total=0, source=SOURCE_SYNTHETIC_FIXTURE)
        res = verify_approval_before_execution(
            {"name": "模拟首个客户"},
            {"name": "模拟首个客户"},
            action="create",
            existing_customers=empty_complete,
        )
        self.assertEqual(res.decision, "EXECUTE")


if __name__ == "__main__":
    unittest.main()
