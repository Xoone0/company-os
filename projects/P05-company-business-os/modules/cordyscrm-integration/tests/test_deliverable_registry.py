"""Synthetic regression suite for the Track 1A deliverable registry (`C-DELIVERABLE-001`, DR#01–25)."""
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
    FIXED_STATUS,
    GENESIS_HASH,
    LIVE_EXISTING_TOOL_DO_NOT_ALLOWLIST,
    REASON_MESSAGES,
    TOOL_NAME_PLACEHOLDER,
    DeliverableRegistry,
    DeliverableRegistryError,
    DeliverableRequirementCatalog,
    RolePolicy,
    _event_digest,
    _hashable_fields,
    verify_chain,
)
from handover_delivery_service import DeliveryLedger, DeliveryRecord, HandoverRecord
from maintenance_service import ExecutionMode, ExecutionModeError

AS_OF = date(2026, 11, 28)
CUTOVER = date(2026, 6, 30)
SHA_A = "a" * 64
SHA_B = "b" * 64
_DROP = object()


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
        "submitted_on": "2026-11-20",
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not _DROP}


class DeliverableRegistryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = DeliverableRequirementCatalog.from_fixture(load_fixture("deliverable_catalog.json"))
        self.ledger = make_ledger()
        self.reg = DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, role_policy=candidate_policy())

    def test_dr01_valid_registration_accepted_with_server_fixed_ready_and_audit(self):
        res = self.reg.register(request(), verified_caller_role="Project Agent")
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertEqual(res.reasons, ())
        self.assertEqual(res.warnings, ())
        self.assertIsNotNone(res.entry_id)
        entry = self.reg.entries[res.entry_id]
        self.assertEqual(entry.project_id, "PRJ-SYN-A")
        self.assertEqual(entry.submitted_by_role, "Project Agent")
        self.assertEqual(entry.status, FIXED_STATUS)
        self.assertFalse(entry.legacy_in_flight)
        log = self.reg.audit_log
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0].decision, DECISION_ACCEPTED)
        self.assertEqual(log[0].status, FIXED_STATUS)
        self.assertEqual(log[0].prev_hash, GENESIS_HASH)
        self.assertFalse(log[0].policy_confirmed)
        self.assertTrue(verify_chain(log))

    def test_dr02_default_policy_is_deny_all(self):
        reg = DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF)
        res = reg.register(request(), verified_caller_role="Project Agent")
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("ROLE_DENIED",))
        self.assertEqual(reg.entries, {})
        self.assertIsNone(reg.audit_log[-1].status)
        self.assertIn("DEC-06", REASON_MESSAGES["ROLE_DENIED"])
        self.assertFalse(RolePolicy.deny_all().allows("Project Agent", "in_construction", "construction_log"))

    def test_dr03_role_not_granted_for_type_is_denied(self):
        res = self.reg.register(
            request(deliverable_type="material_checklist", artifact_ref="synthetic://d3/PRJ-SYN-A/materials.pdf"),
            verified_caller_role="Technical Agent",
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("ROLE_DENIED",))
        res2 = self.reg.register(request(request_id="REQ-SYN-0002"), verified_caller_role="Sales Agent")
        self.assertEqual(res2.reasons, ("ROLE_DENIED",))

    def test_dr04_verified_caller_identity_required_and_spoofing_rejected(self):
        # Missing verified caller identity fails closed even if payload claims an authorized role.
        no_caller = self.reg.register(request(submitted_by_role="Project Agent"))
        self.assertEqual(no_caller.decision, DECISION_REJECTED)
        self.assertIn("UNVERIFIED_CALLER_IDENTITY", no_caller.reasons)
        self.assertIsNone(self.reg.audit_log[-1].submitted_by_role)

        # Non-canonical verified caller identity rejected.
        bad_caller = self.reg.register(request(request_id="REQ-SYN-0002"), verified_caller_role="admin")
        self.assertIn("UNVERIFIED_CALLER_IDENTITY", bad_caller.reasons)
        self.assertNotIn("ROLE_DENIED", bad_caller.reasons)
        self.assertIsNone(self.reg.audit_log[-1].submitted_by_role)

        # Payload claiming a different role from verified caller is rejected as spoofing.
        spoof = self.reg.register(
            request(request_id="REQ-SYN-0003", submitted_by_role="Project Agent"),
            verified_caller_role="Technical Agent",
        )
        self.assertEqual(spoof.decision, DECISION_REJECTED)
        self.assertIn("CALLER_ROLE_MISMATCH", spoof.reasons)
        self.assertEqual(self.reg.audit_log[-1].submitted_by_role, "Technical Agent")

        # Payload claiming an unknown role is also rejected.
        bad_claimed = self.reg.register(
            request(request_id="REQ-SYN-0004", submitted_by_role="admin"),
            verified_caller_role="Project Agent",
        )
        self.assertIn("UNKNOWN_ROLE", bad_claimed.reasons)

        # Matching optional submitted_by_role succeeds.
        ok = self.reg.register(
            request(request_id="REQ-SYN-0005", submitted_by_role="Project Agent"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(ok.decision, DECISION_ACCEPTED)

        with self.assertRaises(DeliverableRegistryError):
            RolePolicy.synthetic_candidate({"Root": {("planned", "kickoff_plan")}})
        self.assertEqual(CANONICAL_ROLES, frozenset({"Sales Agent", "Project Agent", "Technical Agent"}))

    def test_dr05_unknown_project_rejected_and_not_echoed_in_audit(self):
        res = self.reg.register(request(project_id="PRJ-NOT-IN-LEDGER"), verified_caller_role="Project Agent")
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("UNKNOWN_PROJECT", res.reasons)
        self.assertIsNone(self.reg.audit_log[-1].project_id)

    def test_dr06_stage_mismatch_and_invalid_stage(self):
        res = self.reg.register(
            request(delivery_stage="pending_acceptance", deliverable_type="acceptance_request"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("STAGE_MISMATCH", res.reasons)
        res2 = self.reg.register(
            request(request_id="REQ-SYN-0002", delivery_stage="done"),
            verified_caller_role="Project Agent",
        )
        self.assertIn("INVALID_STAGE", res2.reasons)

    def test_dr07_deliverable_type_not_required_for_stage(self):
        res = self.reg.register(
            request(deliverable_type="acceptance_certificate"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertIn("DELIVERABLE_TYPE_NOT_REQUIRED", res.reasons)
        res2 = self.reg.register(
            request(request_id="REQ-SYN-0002", deliverable_type="free_text_anything"),
            verified_caller_role="Project Agent",
        )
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
                res = self.reg.register(
                    request(request_id=f"REQ-SYN-1{i:03d}", artifact_ref=ref),
                    verified_caller_role="Project Agent",
                )
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertIn("INVALID_ARTIFACT_REF", res.reasons)
        self.assertEqual(self.reg.entries, {})

    def test_dr09_artifact_sha256_format(self):
        for i, sha in enumerate(("A" * 64, "a" * 63, "g" * 64, "a" * 65)):
            with self.subTest(sha=sha):
                res = self.reg.register(
                    request(request_id=f"REQ-SYN-2{i:03d}", artifact_sha256=sha),
                    verified_caller_role="Project Agent",
                )
                self.assertIn("INVALID_ARTIFACT_SHA256", res.reasons)
                self.assertIsNone(self.reg.audit_log[-1].artifact_sha256)

    def test_dr10_waiver_fields_and_client_status_rejected(self):
        for i, key in enumerate(("waiver_reason", "waiver", "Waiver_Approver_Role")):
            with self.subTest(key=key):
                res = self.reg.register(
                    request(request_id=f"REQ-SYN-3{i:03d}", **{key: "synthetic"}),
                    verified_caller_role="Project Agent",
                )
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertIn("WAIVER_PENDING_DEC_03", res.reasons)
                self.assertNotIn("UNKNOWN_FIELD", res.reasons)
                self.assertTrue(any("豁免待 DEC-03" in m for m in res.messages))

        # Field blocker: wf_deliverable_add accepts status=waived; this entry point rejects status=waived
        # as WAIVER_PENDING_DEC_03 and rejects any other client status as STATUS_SERVER_FIXED.
        waived = self.reg.register(
            request(request_id="REQ-SYN-3100", status="waived"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(waived.decision, DECISION_REJECTED)
        self.assertEqual(waived.reasons, ("WAIVER_PENDING_DEC_03",))

        waived_upper = self.reg.register(
            request(request_id="REQ-SYN-3101", status="WAIVED"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(waived_upper.reasons, ("WAIVER_PENDING_DEC_03",))

        client_ready = self.reg.register(
            request(request_id="REQ-SYN-3102", status="ready"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(client_ready.decision, DECISION_REJECTED)
        self.assertEqual(client_ready.reasons, ("STATUS_SERVER_FIXED",))
        self.assertEqual(self.reg.entries, {})
        self.assertEqual(LIVE_EXISTING_TOOL_DO_NOT_ALLOWLIST, "wf_deliverable_add")

    def test_dr11_unknown_and_missing_fields_rejected(self):
        res = self.reg.register(request(extra_field="x"), verified_caller_role="Project Agent")
        self.assertEqual(res.reasons, ("UNKNOWN_FIELD",))
        res2 = self.reg.register(
            request(request_id="REQ-SYN-0002", artifact_sha256=_DROP),
            verified_caller_role="Project Agent",
        )
        self.assertIn("MISSING_FIELD", res2.reasons)
        res3 = self.reg.register(
            request(request_id="REQ-SYN-0003", submitted_on=20261120),
            verified_caller_role="Project Agent",
        )
        self.assertIn("MISSING_FIELD", res3.reasons)
        res4 = self.reg.register(
            request(request_id="REQ-SYN-0004", project_id="   "),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res4.reasons, ("MISSING_FIELD",))

    def test_dr12_synthetic_marker_required(self):
        res = self.reg.register(request(_fixture_marker=_DROP), verified_caller_role="Project Agent")
        self.assertEqual(res.reasons, ("SYNTHETIC_MARKER_MISSING",))
        res2 = self.reg.register(
            request(request_id="REQ-SYN-0002", _fixture_marker="PRODUCTION"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res2.reasons, ("SYNTHETIC_MARKER_MISSING",))
        res3 = self.reg.register(["not", "a", "mapping"], verified_caller_role="Project Agent")
        self.assertEqual(res3.reasons, ("PAYLOAD_NOT_MAPPING",))

    def test_dr13_idempotent_replay_and_content_dedupe(self):
        first = self.reg.register(request(), verified_caller_role="Project Agent")
        replay = self.reg.register(request(), verified_caller_role="Project Agent")
        self.assertEqual(replay.decision, DECISION_DUPLICATE)
        self.assertEqual(replay.entry_id, first.entry_id)
        same_content = self.reg.register(
            request(request_id="REQ-SYN-0002"),
            verified_caller_role="Technical Agent",
        )
        self.assertEqual(same_content.decision, DECISION_DUPLICATE)
        self.assertEqual(same_content.entry_id, first.entry_id)
        new_content = self.reg.register(
            request(request_id="REQ-SYN-0003", artifact_sha256=SHA_B, artifact_ref="synthetic://d3/PRJ-SYN-A/log-v2.pdf"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(new_content.decision, DECISION_ACCEPTED)
        self.assertEqual(len(self.reg.entries), 2)
        self.assertEqual(len(self.reg.audit_log), 4)
        self.assertTrue(verify_chain(self.reg.audit_log))

    def test_dr14_request_id_reuse_with_different_content_or_caller_rejected(self):
        self.reg.register(request(), verified_caller_role="Project Agent")
        res = self.reg.register(request(artifact_sha256=SHA_B), verified_caller_role="Project Agent")
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("REQUEST_ID_CONFLICT",))
        res_other_caller = self.reg.register(request(), verified_caller_role="Technical Agent")
        self.assertEqual(res_other_caller.reasons, ("REQUEST_ID_CONFLICT",))
        self.assertEqual(len(self.reg.entries), 1)
        res2 = self.reg.register(request(request_id="short"), verified_caller_role="Project Agent")
        self.assertIn("INVALID_REQUEST_ID", res2.reasons)
        self.assertIsNone(self.reg.audit_log[-1].request_id)

    def test_dr15_legacy_in_flight_project_accepted_but_flagged(self):
        res = self.reg.register(
            request(project_id="PRJ-SYN-LEGACY", artifact_ref="synthetic://d3/PRJ-SYN-LEGACY/log.pdf"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertEqual(res.warnings, ("LEGACY_IN_FLIGHT_FLAGGED",))
        self.assertTrue(self.reg.entries[res.entry_id].legacy_in_flight)
        self.assertTrue(self.reg.audit_log[-1].legacy_in_flight)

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
        res2 = reg2.register(
            request(project_id="PRJ-SYN-LEG-HO", artifact_ref="synthetic://d3/PRJ-SYN-LEG-HO/log.pdf"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res2.decision, DECISION_ACCEPTED)
        self.assertEqual(res2.warnings, ("LEGACY_IN_FLIGHT_FLAGGED",))
        self.assertTrue(reg2.audit_log[-1].legacy_in_flight)

    def test_dr16_non_synthetic_modes_and_confirmed_policy_refused(self):
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, mode=ExecutionMode.READONLY_VERIFIED)
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, mode="SYNTHETIC_OFFLINE")
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(object(), self.catalog, as_of=AS_OF)
        with self.assertRaises(TypeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of="2026-11-28")
        # Confirmed RolePolicy must be refused in SYNTHETIC_OFFLINE before DEC-06.
        confirmed_policy = RolePolicy(
            grants={"Project Agent": frozenset({("in_construction", "construction_log")})},
            confirmed=True,
        )
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(self.ledger, self.catalog, as_of=AS_OF, role_policy=confirmed_policy)
        # Non-synthetic catalog source must also be refused in SYNTHETIC_OFFLINE.
        non_syn_catalog = DeliverableRequirementCatalog(
            requirements=self.catalog.requirements,
            source="live_workflow_db",
        )
        with self.assertRaises(ExecutionModeError):
            DeliverableRegistry(self.ledger, non_syn_catalog, as_of=AS_OF)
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
                res = self.reg.register(
                    request(request_id=f"REQ-SYN-4{i:03d}", note=note),
                    verified_caller_role="Project Agent",
                )
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertTrue({"NOTE_CONTAINS_CONTACT_OR_URL", "INVALID_NOTE"} & set(res.reasons))
        ok = self.reg.register(
            request(request_id="REQ-SYN-4999", note="第二批施工日志，合成样例"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(ok.decision, DECISION_ACCEPTED)
        dumped = json.dumps([e.__dict__ for e in self.reg.audit_log], ensure_ascii=False, default=list)
        for needle in ("第二批施工日志", "138 0013", "someone@", "https://", "synthetic://"):
            self.assertNotIn(needle, dumped)

    def test_dr18_submitted_on_bounds(self):
        res = self.reg.register(request(submitted_on="2026-12-01"), verified_caller_role="Project Agent")
        self.assertIn("SUBMITTED_ON_IN_FUTURE", res.reasons)
        res2 = self.reg.register(
            request(request_id="REQ-SYN-0002", submitted_on="2026-08-31"),
            verified_caller_role="Project Agent",
        )
        self.assertIn("SUBMITTED_ON_BEFORE_PROJECT", res2.reasons)
        res3 = self.reg.register(
            request(request_id="REQ-SYN-0003", submitted_on="2026-11-20T10:00:00+08:00"),
            verified_caller_role="Project Agent",
        )
        self.assertIn("INVALID_SUBMITTED_ON", res3.reasons)

    def test_dr19_audit_chain_detects_tampering_reordering_and_truncation_of_head(self):
        self.reg.register(request(), verified_caller_role="Project Agent")
        self.reg.register(request(request_id="REQ-SYN-0002"), verified_caller_role="admin")
        self.reg.register(
            request(request_id="REQ-SYN-0003", artifact_sha256=SHA_B, artifact_ref="synthetic://d3/PRJ-SYN-A/log-v2.pdf"),
            verified_caller_role="Project Agent",
        )
        log = list(self.reg.audit_log)
        self.assertTrue(verify_chain(log))
        tampered = log.copy()
        tampered[1] = replace(log[1], decision=DECISION_ACCEPTED)
        self.assertFalse(verify_chain(tampered))
        self.assertFalse(verify_chain([log[0], log[2], log[1]]))
        self.assertFalse(verify_chain(log[1:]))
        forged_head = replace(log[0], legacy_in_flight=True)
        forged_head = replace(forged_head, event_hash=_event_digest(_hashable_fields(forged_head)))
        self.assertFalse(verify_chain([forged_head, log[1], log[2]]))
        self.assertEqual([e.decision for e in log], [DECISION_ACCEPTED, DECISION_REJECTED, DECISION_ACCEPTED])

    def test_dr20_inputs_not_mutated_and_entries_read_only(self):
        payload = request(note="合成说明")
        snapshot = copy.deepcopy(payload)
        res = self.reg.register(payload, verified_caller_role="Project Agent")
        self.assertEqual(payload, snapshot)
        with self.assertRaises(TypeError):
            self.reg.entries["X"] = None  # type: ignore[index]
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertTrue(TOOL_NAME_PLACEHOLDER.startswith("PENDING_"))

    def test_dr21_trailing_newlines_rejected_by_fullmatch_and_cannot_split_dedupe(self):
        first = self.reg.register(request(), verified_caller_role="Project Agent")
        self.assertEqual(first.decision, DECISION_ACCEPTED)

        # Exact PR #19 P2 reproduction: sha256 + "\n" must NOT pass or create a second entry.
        sha_nl = self.reg.register(
            request(request_id="REQ-SYN-5001", artifact_sha256=SHA_A + "\n"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(sha_nl.decision, DECISION_REJECTED)
        self.assertEqual(sha_nl.reasons, ("INVALID_ARTIFACT_SHA256",))

        req_nl = self.reg.register(
            request(request_id="REQ-SYN-5002\n"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(req_nl.decision, DECISION_REJECTED)
        self.assertIn("INVALID_REQUEST_ID", req_nl.reasons)

        ref_nl = self.reg.register(
            request(request_id="REQ-SYN-5003", artifact_ref="synthetic://d3/PRJ-SYN-A/log.pdf\n"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(ref_nl.decision, DECISION_REJECTED)
        self.assertIn("INVALID_ARTIFACT_REF", ref_nl.reasons)

        date_nl = self.reg.register(
            request(request_id="REQ-SYN-5004", submitted_on="2026-11-20\n"),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(date_nl.decision, DECISION_REJECTED)
        self.assertIn("INVALID_SUBMITTED_ON", date_nl.reasons)

        caller_nl = self.reg.register(
            request(request_id="REQ-SYN-5005"),
            verified_caller_role="Project Agent\n",
        )
        self.assertEqual(caller_nl.decision, DECISION_REJECTED)
        self.assertIn("UNVERIFIED_CALLER_IDENTITY", caller_nl.reasons)

        self.assertEqual(len(self.reg.entries), 1)

    def test_dr22_trailing_newlines_rejected_in_catalog_and_policy_tokens(self):
        with self.assertRaises(DeliverableRegistryError):
            DeliverableRequirementCatalog.from_fixture(
                {"_fixture_marker": SYNTHETIC_MARKER, "requirements": {"planned": ["kickoff_plan\n"]}}
            )
        with self.assertRaises(DeliverableRegistryError):
            RolePolicy.synthetic_candidate({"Project Agent": {("planned", "kickoff_plan\n")}})

    def test_dr23_replay_with_waived_status_or_spoofed_role_rejected(self):
        self.reg.register(request(), verified_caller_role="Project Agent")
        res = self.reg.register(request(status="waived"), verified_caller_role="Project Agent")
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("WAIVER_PENDING_DEC_03",))
        res2 = self.reg.register(request(submitted_by_role="Technical Agent"), verified_caller_role="Project Agent")
        self.assertEqual(res2.decision, DECISION_REJECTED)
        self.assertIn("CALLER_ROLE_MISMATCH", res2.reasons)

    def test_dr24_rejected_requests_with_unserializable_or_cyclic_fields_audit_before_exit(self):
        self.reg.register(request(), verified_caller_role="Project Agent")
        cyclic: dict = {}
        cyclic["self"] = cyclic
        mixed_keys = {1: "a", "b": 2}
        bad_payloads = (
            (request(request_id="REQ-SYN-6001", note=mixed_keys), "INVALID_NOTE"),
            (request(request_id="REQ-SYN-6002", note=cyclic), "INVALID_NOTE"),
            (request(request_id="REQ-SYN-6003", project_id=mixed_keys), "MISSING_FIELD"),
            (request(request_id="REQ-SYN-6004", submitted_by_role=cyclic), "UNKNOWN_ROLE"),
            ({**request(request_id="REQ-SYN-6005"), 99: "non_str_key"}, "UNKNOWN_FIELD"),
            # Reusing an existing request_id with an unserializable note still audits rejection cleanly.
            (request(note=mixed_keys), "INVALID_NOTE"),
        )
        start_audit = len(self.reg.audit_log)
        for idx, (payload, expected_reason) in enumerate(bad_payloads, start=1):
            with self.subTest(case=idx, expected=expected_reason):
                res = self.reg.register(payload, verified_caller_role="Project Agent")
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertIn(expected_reason, res.reasons)
                self.assertEqual(len(self.reg.audit_log), start_audit + idx)
                self.assertEqual(self.reg.audit_log[-1].decision, DECISION_REJECTED)
        self.assertEqual(len(self.reg.entries), 1)
        self.assertTrue(verify_chain(self.reg.audit_log))

    def test_dr25_explicit_null_submitted_by_role_validated_and_rejected(self):
        res = self.reg.register(
            request(request_id="REQ-SYN-7001", submitted_by_role=None),
            verified_caller_role="Project Agent",
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("UNKNOWN_ROLE",))
        self.assertEqual(self.reg.entries, {})
        self.assertEqual(self.reg.audit_log[-1].decision, DECISION_REJECTED)
        self.assertEqual(self.reg.audit_log[-1].reasons, ("UNKNOWN_ROLE",))
        self.assertTrue(verify_chain(self.reg.audit_log))


if __name__ == "__main__":
    unittest.main()
