"""Synthetic regression suite for the Track 1A deliverable registry (`C-DELIVERABLE-001`, DR#01–20)."""
from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters.crm_adapter import SOURCE_SYNTHETIC_FIXTURE, SYNTHETIC_MARKER
from deliverable_registry import (
    CANONICAL_ROLES,
    DECISION_ACCEPTED,
    DECISION_DUPLICATE,
    DECISION_REJECTED,
    GENESIS_HASH,
    REASON_MESSAGES,
    TOOL_NAME_PLACEHOLDER,
    DeliverableRegistry,
    DeliverableRegistryError,
    DeliverableRequirementCatalog,
    RolePolicy,
    verify_chain,
)
from handover_delivery_service import DeliveryLedger, DeliveryRecord
from maintenance_service import ExecutionMode, ExecutionModeError

AS_OF = date(2026, 11, 28)
CUTOVER = date(2026, 6, 30)
SHA_A = "a" * 64
SHA_B = "b" * 64


def load_fixture(name: str) -> dict:
    return json.loads(
        (ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8")
    )


def make_ledger() -> DeliveryLedger:
    records = [
        DeliveryRecord(
            project_id="PRJ-SYN-A",
            handover_id="HO-SYN-A",
            crm_customer_id="CRM-SYN-1",
            delivery_stage="in_construction",
            source=SOURCE_SYNTHETIC_FIXTURE,
            created_on="2026-09-01",
        ),
        DeliveryRecord(
            project_id="PRJ-SYN-P",
            handover_id="HO-SYN-P",
            crm_customer_id="CRM-SYN-2",
            delivery_stage="pending_acceptance",
            source=SOURCE_SYNTHETIC_FIXTURE,
            created_on="2026-08-01",
        ),
        DeliveryRecord(
            project_id="PRJ-SYN-LEGACY",
            handover_id=None,
            crm_customer_id="CRM-SYN-3",
            delivery_stage="in_construction",
            source=SOURCE_SYNTHETIC_FIXTURE,
            legacy_grandfathered=True,
            legacy_waiver_reason="synthetic pre-cutover in-flight project",
            created_on="2026-03-01",
        ),
    ]
    return DeliveryLedger.build(
        [],
        records,
        known_customer_ids={"CRM-SYN-1", "CRM-SYN-2", "CRM-SYN-3"},
        as_of=AS_OF,
        legacy_cutover_date=CUTOVER,
    )


def candidate_policy() -> RolePolicy:
    return RolePolicy.synthetic_candidate({
        "Project Agent": {
            ("in_construction", "construction_log"),
            ("in_construction", "material_checklist"),
            ("pending_acceptance", "acceptance_request"),
        },
        "Technical Agent": {
            ("in_construction", "construction_log"),
            ("pending_acceptance", "test_report"),
        },
    })


def request(**overrides) -> dict:
    base = {
        "_fixture_marker": SYNTHETIC_MARKER,
        "request_id": "REQ-SYN-0001",
        "project_id": "PRJ-SYN-A",
        "delivery_stage": "in_construction",
        "deliverable_type": "construction_log",
        "artifact_ref": "synthetic://d3/PRJ-SYN-A/construction_log.pdf",
        "artifact_sha256": SHA_A,
        "submitted_by_role": "Project Agent",
        "submitted_on": "2026-11-20",
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not _DROP}


_DROP = object()


class DeliverableRegistryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = DeliverableRequirementCatalog.from_fixture(load_fixture("deliverable_catalog.json"))
        self.ledger = make_ledger()
        self.reg = DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, role_policy=candidate_policy())

    def test_dr01_valid_registration_accepted_with_audit(self):
        res = self.reg.register(request())
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertEqual(res.reasons, ())
        self.assertEqual(res.warnings, ())
        self.assertIsNotNone(res.entry_id)
        entry = self.reg.entries[res.entry_id]
        self.assertEqual(entry.project_id, "PRJ-SYN-A")
        self.assertFalse(entry.legacy_in_flight)
        log = self.reg.audit_log
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0].decision, DECISION_ACCEPTED)
        self.assertEqual(log[0].prev_hash, GENESIS_HASH)
        self.assertFalse(log[0].policy_confirmed)
        self.assertTrue(verify_chain(log))

    def test_dr02_default_policy_is_deny_all(self):
        reg = DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF)
        res = reg.register(request())
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("ROLE_DENIED",))
        self.assertEqual(reg.entries, {})
        self.assertIn("DEC-06", REASON_MESSAGES["ROLE_DENIED"])
        self.assertFalse(RolePolicy.deny_all().allows("Project Agent", "in_construction", "construction_log"))

    def test_dr03_role_not_granted_for_type_is_denied(self):
        res = self.reg.register(request(submitted_by_role="Technical Agent", deliverable_type="material_checklist",
                                        artifact_ref="synthetic://d3/PRJ-SYN-A/materials.pdf"))
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("ROLE_DENIED",))
        res2 = self.reg.register(request(request_id="REQ-SYN-0002", submitted_by_role="Sales Agent"))
        self.assertEqual(res2.reasons, ("ROLE_DENIED",))

    def test_dr04_unknown_or_non_canonical_role_rejected(self):
        res = self.reg.register(request(submitted_by_role="admin"))
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("UNKNOWN_ROLE", res.reasons)
        self.assertNotIn("ROLE_DENIED", res.reasons)
        self.assertIsNone(self.reg.audit_log[-1].submitted_by_role)
        with self.assertRaises(DeliverableRegistryError):
            RolePolicy.synthetic_candidate({"Root": {("planned", "kickoff_plan")}})
        self.assertEqual(CANONICAL_ROLES, frozenset({"Sales Agent", "Project Agent", "Technical Agent"}))

    def test_dr05_unknown_project_rejected_and_not_echoed_in_audit(self):
        res = self.reg.register(request(project_id="PRJ-NOT-IN-LEDGER"))
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("UNKNOWN_PROJECT", res.reasons)
        self.assertIsNone(self.reg.audit_log[-1].project_id)

    def test_dr06_stage_mismatch_and_invalid_stage(self):
        res = self.reg.register(request(delivery_stage="pending_acceptance", deliverable_type="acceptance_request"))
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("STAGE_MISMATCH", res.reasons)
        res2 = self.reg.register(request(request_id="REQ-SYN-0002", delivery_stage="done"))
        self.assertIn("INVALID_STAGE", res2.reasons)

    def test_dr07_deliverable_type_not_required_for_stage(self):
        res = self.reg.register(request(deliverable_type="acceptance_certificate"))
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("DELIVERABLE_TYPE_NOT_REQUIRED", res.reasons)
        res2 = self.reg.register(request(request_id="REQ-SYN-0002", deliverable_type="free_text_anything"))
        self.assertIn("DELIVERABLE_TYPE_NOT_REQUIRED", res2.reasons)
        self.assertIsNone(self.reg.audit_log[-1].deliverable_type)

    def test_dr08_artifact_ref_must_be_controlled_synthetic_reference(self):
        bad_refs = (
            "https://files.example.invalid/x.pdf",
            "http://198.51.100.7/x.pdf",
            "synthetic://198.51.100.7/x.pdf",
            "synthetic://d3/198.51.100.7/x.pdf",
            "synthetic://host.example/x.pdf",
            "synthetic://d3",
            "synthetic://d3/./x.pdf",
            "file:///etc/passwd",
            "/srv/share/x.pdf",
            "C:\\share\\x.pdf",
            "synthetic://d3/../secrets",
            "synthetic://",
            "synthetic://host name/x",
            "smb://share/x",
        )
        for i, ref in enumerate(bad_refs):
            with self.subTest(ref=ref):
                res = self.reg.register(request(request_id=f"REQ-SYN-1{i:03d}", artifact_ref=ref))
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertIn("INVALID_ARTIFACT_REF", res.reasons)
        self.assertEqual(self.reg.entries, {})

    def test_dr09_artifact_sha256_format(self):
        for i, sha in enumerate(("A" * 64, "a" * 63, "g" * 64, "a" * 65)):
            with self.subTest(sha=sha):
                res = self.reg.register(request(request_id=f"REQ-SYN-2{i:03d}", artifact_sha256=sha))
                self.assertIn("INVALID_ARTIFACT_SHA256", res.reasons)
                self.assertIsNone(self.reg.audit_log[-1].artifact_sha256)

    def test_dr10_waiver_fields_rejected_pending_dec03(self):
        for i, key in enumerate(("waiver_reason", "waiver", "Waiver_Approver_Role")):
            with self.subTest(key=key):
                res = self.reg.register(request(request_id=f"REQ-SYN-3{i:03d}", **{key: "synthetic"}))
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertIn("WAIVER_PENDING_DEC_03", res.reasons)
                self.assertNotIn("UNKNOWN_FIELD", res.reasons)
                self.assertTrue(any("豁免待 DEC-03" in m for m in res.messages))
        self.assertEqual(self.reg.entries, {})

    def test_dr11_unknown_and_missing_fields_rejected(self):
        res = self.reg.register(request(extra_field="x"))
        self.assertEqual(res.reasons, ("UNKNOWN_FIELD",))
        res2 = self.reg.register(request(request_id="REQ-SYN-0002", artifact_sha256=_DROP))
        self.assertIn("MISSING_FIELD", res2.reasons)
        res3 = self.reg.register(request(request_id="REQ-SYN-0003", submitted_on=20261120))
        self.assertIn("MISSING_FIELD", res3.reasons)
        res4 = self.reg.register(request(request_id="REQ-SYN-0004", project_id="   "))
        self.assertEqual(res4.reasons, ("MISSING_FIELD",))

    def test_dr12_synthetic_marker_required(self):
        res = self.reg.register(request(_fixture_marker=_DROP))
        self.assertEqual(res.reasons, ("SYNTHETIC_MARKER_MISSING",))
        res2 = self.reg.register(request(request_id="REQ-SYN-0002", _fixture_marker="PRODUCTION"))
        self.assertEqual(res2.reasons, ("SYNTHETIC_MARKER_MISSING",))
        res3 = self.reg.register(["not", "a", "mapping"])
        self.assertEqual(res3.reasons, ("PAYLOAD_NOT_MAPPING",))

    def test_dr13_idempotent_replay_and_content_dedupe(self):
        first = self.reg.register(request())
        replay = self.reg.register(request())
        self.assertEqual(replay.decision, DECISION_DUPLICATE)
        self.assertEqual(replay.entry_id, first.entry_id)
        same_content = self.reg.register(request(request_id="REQ-SYN-0002", submitted_by_role="Technical Agent"))
        self.assertEqual(same_content.decision, DECISION_DUPLICATE)
        self.assertEqual(same_content.entry_id, first.entry_id)
        new_content = self.reg.register(request(request_id="REQ-SYN-0003", artifact_sha256=SHA_B,
                                                artifact_ref="synthetic://d3/PRJ-SYN-A/log-v2.pdf"))
        self.assertEqual(new_content.decision, DECISION_ACCEPTED)
        self.assertEqual(len(self.reg.entries), 2)
        self.assertEqual(len(self.reg.audit_log), 4)
        self.assertTrue(verify_chain(self.reg.audit_log))

    def test_dr14_request_id_reuse_with_different_content_rejected(self):
        self.reg.register(request())
        res = self.reg.register(request(artifact_sha256=SHA_B))
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("REQUEST_ID_CONFLICT",))
        self.assertEqual(len(self.reg.entries), 1)
        res2 = self.reg.register(request(request_id="short"))
        self.assertIn("INVALID_REQUEST_ID", res2.reasons)
        self.assertIsNone(self.reg.audit_log[-1].request_id)

    def test_dr15_legacy_in_flight_project_accepted_but_flagged(self):
        res = self.reg.register(request(project_id="PRJ-SYN-LEGACY",
                                        artifact_ref="synthetic://d3/PRJ-SYN-LEGACY/log.pdf"))
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertEqual(res.warnings, ("LEGACY_IN_FLIGHT_FLAGGED",))
        self.assertTrue(self.reg.entries[res.entry_id].legacy_in_flight)
        self.assertTrue(self.reg.audit_log[-1].legacy_in_flight)

        # Also flag a project whose linked handover (rather than delivery itself) is legacy_grandfathered.
        from handover_delivery_service import HandoverRecord

        legacy_h = HandoverRecord(
            handover_id="HO-SYN-LEG",
            crm_customer_id="CRM-SYN-4",
            contract_ref=None,
            contract_status="unknown",
            source=SOURCE_SYNTHETIC_FIXTURE,
            legacy_grandfathered=True,
            legacy_waiver_reason="synthetic pre-cutover handover",
            created_on="2026-02-01",
        )
        linked_d = DeliveryRecord(
            project_id="PRJ-SYN-LEG-HO",
            handover_id="HO-SYN-LEG",
            crm_customer_id="CRM-SYN-4",
            delivery_stage="in_construction",
            source=SOURCE_SYNTHETIC_FIXTURE,
            created_on="2026-02-15",
        )
        ledger2 = DeliveryLedger.build(
            [legacy_h], [linked_d], known_customer_ids={"CRM-SYN-4"}, as_of=AS_OF, legacy_cutover_date=CUTOVER
        )
        reg2 = DeliverableRegistry(ledger2, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        res2 = reg2.register(request(project_id="PRJ-SYN-LEG-HO",
                                     artifact_ref="synthetic://d3/PRJ-SYN-LEG-HO/log.pdf"))
        self.assertEqual(res2.decision, DECISION_ACCEPTED)
        self.assertEqual(res2.warnings, ("LEGACY_IN_FLIGHT_FLAGGED",))
        self.assertTrue(reg2.audit_log[-1].legacy_in_flight)

    def test_dr16_non_synthetic_modes_refused(self):
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, mode=ExecutionMode.READONLY_VERIFIED)
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, mode="SYNTHETIC_OFFLINE")
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(object(), self.catalog, as_of=AS_OF)
        with self.assertRaises(TypeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of="2026-11-28")
        with self.assertRaises(DeliverableRegistryError):
            DeliverableRequirementCatalog.from_fixture({"requirements": {"planned": ["kickoff_plan"]}})
        with self.assertRaises(DeliverableRegistryError):
            DeliverableRequirementCatalog.from_fixture(
                {"_fixture_marker": SYNTHETIC_MARKER, "error": "upstream", "requirements": {"planned": ["kickoff_plan"]}}
            )
        with self.assertRaises(DeliverableRegistryError):
            DeliverableRequirementCatalog.from_fixture(
                {"_fixture_marker": SYNTHETIC_MARKER, "requirements": {"done": ["x_y"]}}
            )
        with self.assertRaises(DeliverableRegistryError):
            RolePolicy.synthetic_candidate({"Project Agent": {("done", "x_y")}})

    def test_dr17_note_rejects_contact_details_and_urls_and_is_never_audited(self):
        bad_notes = (
            "call 138 0013 8000",
            "mail someone@example.invalid",
            "see https://x.invalid",
            "line1\nline2",
            "x" * 201,
            42,
        )
        for i, note in enumerate(bad_notes):
            with self.subTest(note=note):
                res = self.reg.register(request(request_id=f"REQ-SYN-4{i:03d}", note=note))
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertTrue({"NOTE_CONTAINS_CONTACT_OR_URL", "INVALID_NOTE"} & set(res.reasons))
        ok = self.reg.register(request(request_id="REQ-SYN-4999", note="第二批施工日志，合成样例"))
        self.assertEqual(ok.decision, DECISION_ACCEPTED)
        dumped = json.dumps([e.__dict__ for e in self.reg.audit_log], ensure_ascii=False, default=list)
        for needle in ("第二批施工日志", "138 0013", "someone@", "https://", "synthetic://"):
            self.assertNotIn(needle, dumped)

    def test_dr18_submitted_on_bounds(self):
        res = self.reg.register(request(submitted_on="2026-12-01"))
        self.assertIn("SUBMITTED_ON_IN_FUTURE", res.reasons)
        res2 = self.reg.register(request(request_id="REQ-SYN-0002", submitted_on="2026-08-31"))
        self.assertIn("SUBMITTED_ON_BEFORE_PROJECT", res2.reasons)
        res3 = self.reg.register(request(request_id="REQ-SYN-0003", submitted_on="2026-11-20T10:00:00+08:00"))
        self.assertIn("INVALID_SUBMITTED_ON", res3.reasons)

    def test_dr19_audit_chain_detects_tampering_reordering_and_truncation_of_head(self):
        from deliverable_registry import _event_digest, _hashable_fields

        self.reg.register(request())
        self.reg.register(request(request_id="REQ-SYN-0002", submitted_by_role="admin"))
        self.reg.register(request(request_id="REQ-SYN-0003", artifact_sha256=SHA_B,
                                  artifact_ref="synthetic://d3/PRJ-SYN-A/log-v2.pdf"))
        log = list(self.reg.audit_log)
        self.assertTrue(verify_chain(log))
        tampered = log.copy()
        tampered[1] = replace(log[1], decision=DECISION_ACCEPTED)
        self.assertFalse(verify_chain(tampered))
        self.assertFalse(verify_chain([log[0], log[2], log[1]]))
        self.assertFalse(verify_chain(log[1:]))
        # Attacker mutates log[0] and recomputes log[0].event_hash, leaving log[1].prev_hash stale.
        forged_head = replace(log[0], legacy_in_flight=True)
        forged_head = replace(forged_head, event_hash=_event_digest(_hashable_fields(forged_head)))
        self.assertFalse(verify_chain([forged_head, log[1], log[2]]))
        self.assertEqual([e.decision for e in log], [DECISION_ACCEPTED, DECISION_REJECTED, DECISION_ACCEPTED])

    def test_dr20_inputs_not_mutated_and_entries_read_only(self):
        payload = request(note="合成说明")
        snapshot = copy.deepcopy(payload)
        res = self.reg.register(payload)
        self.assertEqual(payload, snapshot)
        with self.assertRaises(TypeError):
            self.reg.entries["X"] = None  # type: ignore[index]
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertTrue(TOOL_NAME_PLACEHOLDER.startswith("PENDING_"))


if __name__ == "__main__":
    unittest.main()
