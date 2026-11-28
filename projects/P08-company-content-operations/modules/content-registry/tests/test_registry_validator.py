"""Offline unit tests for P08 Company Content Operations registry_validator."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from registry_validator import (
    SYNTHETIC_MARKER,
    ContentRegistryContractError,
    ContentReleaseGateError,
    validate_and_audit_registry,
)


def load_synthetic_card() -> dict:
    fixture = ROOT.parents[3] / "tests" / "fixtures" / "content" / "p08_synthetic_registry.json"
    return json.loads(fixture.read_text(encoding="utf-8"))


class ContentRegistryValidatorTests(unittest.TestCase):
    def setUp(self):
        self.card = load_synthetic_card()

    def test_01_synthetic_template_example_passes_and_locks_external_publish(self):
        audit = validate_and_audit_registry(self.card)
        self.assertEqual(audit.asset_registry_id, "SYNTH-P08-2026-001")
        self.assertEqual(audit.current_version, "v0.3-synth")
        self.assertEqual(audit.review_decision, "HOLD_FOR_REVIEW")
        self.assertEqual(audit.external_publish_state, "BLOCKED_PENDING_RIGHTS_REVIEW")
        self.assertFalse(audit.can_publish_externally)
        self.assertFalse(audit.archive_ready)
        self.assertGreaterEqual(len(audit.blocking_reasons), 4)

    def test_02_rejects_non_company_domain_or_wrong_mode_marker(self):
        for bad_domain in (None, "", "PERSON", "PERSONAL_GROWTH", "HYBRID"):
            with self.subTest(domain=bad_domain):
                doc = copy.deepcopy(self.card)
                doc["domain"] = bad_domain
                with self.assertRaisesRegex(ContentRegistryContractError, "COMPANY"):
                    validate_and_audit_registry(doc)

        unmarked = copy.deepcopy(self.card)
        unmarked.pop("data_marker")
        with self.assertRaisesRegex(ContentRegistryContractError, "data_marker"):
            validate_and_audit_registry(unmarked, synthetic_only=True)

        with self.assertRaisesRegex(ContentRegistryContractError, "synthetic-marked"):
            validate_and_audit_registry(self.card, synthetic_only=False)

    def test_03_stage_4_gate_blocks_public_approval_or_publish_when_rights_unverified(self):
        for bad_decision in ("APPROVED_PUBLIC", "APPROVED_INTERNAL"):
            with self.subTest(decision=bad_decision):
                doc = copy.deepcopy(self.card)
                doc["review_decision"] = bad_decision
                with self.assertRaises(ContentReleaseGateError):
                    validate_and_audit_registry(doc)

        doc_pub = copy.deepcopy(self.card)
        doc_pub["external_publish_state"] = "PUBLISHED"
        with self.assertRaises(ContentReleaseGateError):
            validate_and_audit_registry(doc_pub)

        doc_mat_leak = copy.deepcopy(self.card)
        doc_mat_leak["materials"][2]["external_publish_allowed"] = True
        with self.assertRaisesRegex(ContentReleaseGateError, "MAT-03"):
            validate_and_audit_registry(doc_mat_leak)

        doc_false_all_cleared = copy.deepcopy(self.card)
        doc_false_all_cleared["license_status"] = "ALL_CLEARED"
        with self.assertRaisesRegex(ContentReleaseGateError, "ALL_CLEARED"):
            validate_and_audit_registry(doc_false_all_cleared)

    def test_04_verified_cleared_asset_unlocks_publish_and_archive_ready(self):
        verified = copy.deepcopy(self.card)
        verified["data_marker"] = "COMPANY_VERIFIED_CONTENT_V1"
        verified["content_owner"] = "Content Operations Lead Role"
        verified["pre_release_reviewer"] = "Legal Role + Technical Agent"
        verified["planned_channels"] = "Company Official Webinar Channel"
        verified["case_desensitization"] = "DESENSITIZED_VERIFIED"
        verified["license_status"] = "ALL_CLEARED"
        verified["review_decision"] = "APPROVED_PUBLIC"
        verified["external_publish_state"] = "NOT_PUBLISHED"
        verified["archive_index_ref"] = "wiki://d5/energy-carbon/2026/001"
        for mat in verified["materials"]:
            mat["license_status"] = "CLEARED"
            mat["external_publish_allowed"] = True

        audit = validate_and_audit_registry(verified, synthetic_only=False)
        self.assertTrue(audit.can_publish_externally)
        self.assertTrue(audit.archive_ready)
        self.assertEqual(audit.blocking_reasons, ())

        # If planned_channels is still UNKNOWN even when licenses are cleared, APPROVED_PUBLIC is blocked!
        missing_channel = copy.deepcopy(verified)
        missing_channel["planned_channels"] = "UNKNOWN"
        with self.assertRaises(ContentReleaseGateError):
            validate_and_audit_registry(missing_channel, synthetic_only=False)

    def test_05_version_history_and_material_structural_validation(self):
        mismatch_ver = copy.deepcopy(self.card)
        mismatch_ver["current_version"] = "v9.9-synth"
        with self.assertRaisesRegex(ContentRegistryContractError, "current_version"):
            validate_and_audit_registry(mismatch_ver)

        dup_ver = copy.deepcopy(self.card)
        dup_ver["version_history"][1]["version"] = "v0.1-synth"
        with self.assertRaisesRegex(ContentRegistryContractError, "duplicate version"):
            validate_and_audit_registry(dup_ver)

        bad_date = copy.deepcopy(self.card)
        bad_date["version_history"][0]["date"] = "2026-02-30"
        with self.assertRaisesRegex(ContentRegistryContractError, "invalid calendar date"):
            validate_and_audit_registry(bad_date)

        dup_mat = copy.deepcopy(self.card)
        dup_mat["materials"][1]["material_id"] = "MAT-01"
        with self.assertRaisesRegex(ContentRegistryContractError, "duplicate material_id"):
            validate_and_audit_registry(dup_mat)

        bool_spoof = copy.deepcopy(self.card)
        bool_spoof["materials"][0]["external_publish_allowed"] = 0
        with self.assertRaisesRegex(ContentRegistryContractError, "boolean"):
            validate_and_audit_registry(bool_spoof)

        for bad_enum_field, bad_val in (
            ("case_desensitization", "RAW_CUSTOMER_DATA"),
            ("license_status", "GUESSED"),
            ("review_decision", "AUTO_PASS"),
            ("external_publish_state", "LIVE_WITHOUT_REVIEW"),
        ):
            doc = copy.deepcopy(self.card)
            doc[bad_enum_field] = bad_val
            with self.assertRaises(ContentRegistryContractError):
                validate_and_audit_registry(doc)


if __name__ == "__main__":
    unittest.main()
