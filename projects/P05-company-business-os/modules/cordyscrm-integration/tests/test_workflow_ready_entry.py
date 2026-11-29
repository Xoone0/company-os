"""Synthetic regression suite for Track 1A candidate ready-only Workflow MCP entry point (WRE#01–22)."""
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

from adapters.crm_adapter import SYNTHETIC_MARKER
from maintenance_service import ExecutionMode, ExecutionModeError
from workflow_ready_entry import (
    AUTH_BINDING_SERVICE_BEARER_ONLY,
    AUTH_BINDING_SYNTHETIC_VERIFIED,
    CANDIDATE_READY_TOOL_NAME,
    DECISION_ACCEPTED,
    DECISION_DUPLICATE,
    DECISION_REJECTED,
    FIXED_STATUS,
    GENESIS_HASH,
    LEGACY_UNSAFE_TOOL_NAME,
    READONLY_WORKFLOW_TOOLS,
    REASON_MESSAGES,
    WORKFLOW_ROLES,
    WORKFLOW_STAGE_INDEX,
    WORKFLOW_STAGES,
    SyntheticWorkflowBackend,
    VerifiedCallerContext,
    WorkflowDeliverableCatalog,
    WorkflowReadyEntryError,
    WorkflowReadyEntryPoint,
    WorkflowRolePolicy,
    _event_digest,
    _hashable_fields,
    candidate_tool_descriptor,
    validate_allowlist_safety,
    verify_workflow_audit_chain,
)

AS_OF = date(2026, 11, 28)


def load_fixture(name: str) -> dict:
    return json.loads(
        (ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8")
    )


def make_backend(deliverables=None, **kwargs) -> SyntheticWorkflowBackend:
    projects = {
        "PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"},
        "PRJ-WF-002": {"project_id": "PRJ-WF-002", "stage": "acceptance"},
        "PRJ-WF-CLOSED": {"project_id": "PRJ-WF-CLOSED", "stage": "closed"},
        "PRJ-WF-BADSTAGE": {"project_id": "PRJ-WF-BADSTAGE", "stage": "unknown_stage"},
        "PRJ-WF-WRONGID": {"project_id": "PRJ-OTHER", "stage": "executing"},
    }
    return SyntheticWorkflowBackend(projects, deliverables=deliverables, **kwargs)


def candidate_policy() -> WorkflowRolePolicy:
    return WorkflowRolePolicy.synthetic_candidate({
        "project": {
            ("executing", "construction_log"),
            ("executing", "material_checklist"),
            ("acceptance", "acceptance_certificate"),
        },
        "technical": {
            ("executing", "construction_log"),
            ("acceptance", "test_report"),
        },
    })


def caller(role: str = "project", actor_id: str = "actor-syn-01",
           auth_binding: str = AUTH_BINDING_SYNTHETIC_VERIFIED) -> VerifiedCallerContext:
    return VerifiedCallerContext(actor_id=actor_id, role=role, auth_binding=auth_binding)


class WorkflowReadyEntryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = WorkflowDeliverableCatalog.from_fixture(load_fixture("workflow_ready_catalog.json"))
        self.backend = make_backend()
        self.entry = WorkflowReadyEntryPoint(
            self.backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy()
        )

    def test_wre01_verified_vocabulary_tool_descriptor_and_capabilities(self):
        self.assertEqual(
            WORKFLOW_STAGES,
            (
                "signed",
                "contract_check",
                "project_created",
                "handoff",
                "planning",
                "dispatched",
                "executing",
                "writeback",
                "acceptance",
                "closed",
            ),
        )
        self.assertEqual(WORKFLOW_STAGE_INDEX["signed"], 0)
        self.assertEqual(WORKFLOW_STAGE_INDEX["closed"], 9)
        self.assertEqual(WORKFLOW_ROLES, frozenset({"sales", "project", "technical", "boss"}))
        self.assertEqual(READONLY_WORKFLOW_TOOLS, frozenset({"wf_deliverables", "wf_project_get", "wf_capabilities"}))
        self.assertEqual(self.entry.verify_capabilities(), ())

        desc = candidate_tool_descriptor()
        self.assertEqual(desc["name"], CANDIDATE_READY_TOOL_NAME)
        self.assertNotEqual(desc["name"], LEGACY_UNSAFE_TOOL_NAME)
        props = desc["inputSchema"]["properties"]
        self.assertEqual(desc["inputSchema"]["required"], ["project_id", "name"])
        self.assertFalse(desc["inputSchema"]["additionalProperties"])
        for forbidden in ("status", "role", "actor", "waiver", "waiver_reason"):
            self.assertNotIn(forbidden, props)
        self.assertTrue(all(spec["type"] == "string" for spec in props.values()))
        self.assertNotIn("closed", props["stage"]["enum"])

    def test_wre02_valid_registration_forwards_all_strings_with_fixed_ready_and_injected_identity(self):
        res = self.entry.register_ready(
            {
                "project_id": "PRJ-WF-001",
                "name": "construction_log",
                "path": "synthetic://d3/PRJ-WF-001/log.pdf",
                "note": "合成施工日志登记",
            },
            caller=caller(role="project", actor_id="actor-prj-01"),
        )
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertEqual(res.reasons, ())
        self.assertEqual(res.status, FIXED_STATUS)
        self.assertEqual(res.stage, "executing")
        self.assertIsNotNone(res.deliverable_id)

        self.assertEqual(len(self.backend.write_calls), 1)
        sent = self.backend.write_calls[0]
        self.assertTrue(all(isinstance(k, str) and isinstance(v, str) for k, v in sent.items()))
        self.assertEqual(dict(sent), {
            "project_id": "PRJ-WF-001",
            "name": "construction_log",
            "role": "project",
            "actor": "actor-prj-01",
            "status": "ready",
            "stage": "executing",
            "path": "synthetic://d3/PRJ-WF-001/log.pdf",
            "note": "合成施工日志登记",
        })
        ev = self.entry.audit_log[-1]
        self.assertEqual(ev.prev_hash, GENESIS_HASH)
        self.assertEqual(ev.forced_status, "ready")
        self.assertEqual(ev.caller_role, "project")
        self.assertEqual(ev.caller_actor_id, "actor-prj-01")
        self.assertFalse(ev.policy_confirmed)
        self.assertTrue(verify_workflow_audit_chain(self.entry.audit_log))

    def test_wre03_default_role_policy_is_deny_all(self):
        entry = WorkflowReadyEntryPoint(self.backend, self.catalog, as_of=AS_OF)
        res = entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log"},
            caller=caller(role="project"),
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("ROLE_DENIED",))
        self.assertEqual(len(self.backend.write_calls), 0)
        self.assertIn("DEC-06", REASON_MESSAGES["ROLE_DENIED"])
        self.assertIsNone(entry.audit_log[-1].forced_status)

    def test_wre04_missing_or_service_bearer_only_caller_context_rejected(self):
        bad_callers = (
            None,
            "project",
            caller(auth_binding=AUTH_BINDING_SERVICE_BEARER_ONLY),
            caller(auth_binding="live_oauth_unverified"),
            caller(auth_binding=""),
            caller(role="admin"),
            caller(role="project\n"),
            caller(actor_id=""),
            caller(actor_id="a"),
            caller(actor_id="actor-syn-01\n"),
            caller(actor_id="user@example.invalid"),
        )
        for idx, bad in enumerate(bad_callers):
            with self.subTest(idx=idx, bad=bad):
                res = self.entry.register_ready(
                    {"project_id": "PRJ-WF-001", "name": "construction_log"},
                    caller=bad,  # type: ignore[arg-type]
                )
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(res.reasons, ("UNVERIFIED_CALLER_CONTEXT",))
                ev = self.entry.audit_log[-1]
                self.assertIsNone(ev.caller_role)
                self.assertIsNone(ev.caller_actor_id)
                self.assertIsNone(ev.caller_auth_binding)
        self.assertEqual(len(self.backend.write_calls), 0)
        self.assertTrue(verify_workflow_audit_chain(self.entry.audit_log))

    def test_wre05_client_role_and_actor_fields_forbidden(self):
        for payload in (
            {"project_id": "PRJ-WF-001", "name": "construction_log", "role": "project"},
            {"project_id": "PRJ-WF-001", "name": "construction_log", "actor": "actor-syn-01"},
            {"project_id": "PRJ-WF-001", "name": "construction_log", "role": "boss", "actor": "spoof"},
        ):
            with self.subTest(payload=payload):
                res = self.entry.register_ready(payload, caller=caller(role="project"))
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(res.reasons, ("CLIENT_IDENTITY_FIELD_FORBIDDEN",))
        self.assertEqual(len(self.backend.write_calls), 0)

    def test_wre06_client_status_and_waiver_fields_rejected(self):
        for status_val in ("waived", "WAIVED", " waived "):
            res = self.entry.register_ready(
                {"project_id": "PRJ-WF-001", "name": "construction_log", "status": status_val},
                caller=caller(),
            )
            self.assertEqual(res.reasons, ("WAIVER_PENDING_DEC_03",))
            self.assertTrue(any("豁免待 DEC-03" in m for m in res.messages))

        for status_val in ("ready", "", None, 123):
            res = self.entry.register_ready(
                {"project_id": "PRJ-WF-001", "name": "construction_log", "status": status_val},
                caller=caller(),
            )
            self.assertEqual(res.reasons, ("STATUS_SERVER_FIXED",))

        for key in ("waiver", "waiver_reason", "Waiver_By"):
            res = self.entry.register_ready(
                {"project_id": "PRJ-WF-001", "name": "construction_log", key: "skip"},
                caller=caller(),
            )
            self.assertEqual(res.reasons, ("WAIVER_PENDING_DEC_03",))
        self.assertEqual(len(self.backend.write_calls), 0)

    def test_wre07_explicit_null_optional_fields_rejected(self):
        for field_name, reason in (
            ("stage", "INVALID_STAGE"),
            ("path", "INVALID_PATH"),
            ("note", "INVALID_NOTE"),
        ):
            with self.subTest(field=field_name):
                res = self.entry.register_ready(
                    {"project_id": "PRJ-WF-001", "name": "construction_log", field_name: None},
                    caller=caller(),
                )
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(res.reasons, (reason,))
        self.assertEqual(len(self.backend.write_calls), 0)

    def test_wre08_trailing_newlines_rejected_by_fullmatch(self):
        cases = (
            ({"project_id": "PRJ-WF-001\n", "name": "construction_log"}, "INVALID_PROJECT_ID"),
            ({"project_id": "PRJ-WF-001", "name": "construction_log\n"}, "INVALID_DELIVERABLE_NAME"),
            ({"project_id": "PRJ-WF-001", "name": "construction_log", "stage": "executing\n"}, "INVALID_STAGE"),
            (
                {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/log.pdf\n"},
                "INVALID_PATH",
            ),
            ({"project_id": "PRJ-WF-001", "name": "construction_log", "note": "ok\n"}, "INVALID_NOTE"),
        )
        for payload, reason in cases:
            with self.subTest(reason=reason):
                res = self.entry.register_ready(payload, caller=caller())
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertIn(reason, res.reasons)
        with self.assertRaises(WorkflowReadyEntryError):
            WorkflowDeliverableCatalog.from_fixture(
                {"_fixture_marker": SYNTHETIC_MARKER, "requirements": {"executing": ["construction_log\n"]}}
            )
        with self.assertRaises(WorkflowReadyEntryError):
            WorkflowRolePolicy.synthetic_candidate({"project": {("executing", "construction_log\n")}})
        self.assertEqual(len(self.backend.write_calls), 0)

    def test_wre09_unknown_project_and_corrupt_wf_project_get_fail_closed(self):
        missing = self.entry.register_ready(
            {"project_id": "PRJ-DOES-NOT-EXIST", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(missing.reasons, ("UNKNOWN_PROJECT",))
        self.assertIsNone(self.entry.audit_log[-1].project_id)

        bad_stage = self.entry.register_ready(
            {"project_id": "PRJ-WF-BADSTAGE", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(bad_stage.reasons, ("INVALID_PROJECT_STAGE",))

        wrong_id = self.entry.register_ready(
            {"project_id": "PRJ-WF-WRONGID", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(wrong_id.reasons, ("BACKEND_READ_ERROR",))

        err_entry = WorkflowReadyEntryPoint(
            make_backend(fail_project_get=True), self.catalog, as_of=AS_OF, role_policy=candidate_policy()
        )
        err = err_entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(err.reasons, ("BACKEND_READ_ERROR",))

    def test_wre10_closed_terminal_stage_rejected(self):
        res = self.entry.register_ready(
            {"project_id": "PRJ-WF-CLOSED", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("PROJECT_CLOSED",))
        with self.assertRaises(WorkflowReadyEntryError):
            WorkflowDeliverableCatalog.from_fixture(
                {"_fixture_marker": SYNTHETIC_MARKER, "requirements": {"closed": ["final_doc"]}}
            )
        with self.assertRaises(WorkflowReadyEntryError):
            WorkflowRolePolicy.synthetic_candidate({"project": {("closed", "final_doc")}})

    def test_wre11_stage_mismatch_rejected_and_matching_stage_accepted(self):
        bad = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "stage": "acceptance"},
            caller=caller(),
        )
        self.assertEqual(bad.decision, DECISION_REJECTED)
        self.assertEqual(bad.reasons, ("STAGE_MISMATCH",))

        ok = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "stage": "executing"},
            caller=caller(),
        )
        self.assertEqual(ok.decision, DECISION_ACCEPTED)
        self.assertEqual(ok.stage, "executing")

    def test_wre12_deliverable_not_required_for_stage_rejected(self):
        res = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "acceptance_certificate"},
            caller=caller(),
        )
        self.assertIn("DELIVERABLE_NOT_REQUIRED_FOR_STAGE", res.reasons)
        res2 = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "unlisted_artifact"},
            caller=caller(),
        )
        self.assertIn("DELIVERABLE_NOT_REQUIRED_FOR_STAGE", res2.reasons)
        self.assertIsNone(self.entry.audit_log[-1].deliverable_name)

    def test_wre13_role_not_granted_is_denied(self):
        res_tech = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "material_checklist"},
            caller=caller(role="technical"),
        )
        self.assertEqual(res_tech.reasons, ("ROLE_DENIED",))
        for role in ("sales", "boss"):
            res = self.entry.register_ready(
                {"project_id": "PRJ-WF-001", "name": "construction_log"},
                caller=caller(role=role),
            )
            self.assertEqual(res.reasons, ("ROLE_DENIED",))
        self.assertEqual(len(self.backend.write_calls), 0)

    def test_wre14_idempotent_replay_returns_duplicate_with_zero_extra_writes(self):
        first = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/log.pdf"},
            caller=caller(role="project"),
        )
        self.assertEqual(first.decision, DECISION_ACCEPTED)
        replay = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/log.pdf"},
            caller=caller(role="technical", actor_id="actor-tech-02"),
        )
        self.assertEqual(replay.decision, DECISION_DUPLICATE)
        self.assertEqual(replay.deliverable_id, first.deliverable_id)
        self.assertEqual(replay.status, FIXED_STATUS)
        self.assertEqual(len(self.backend.write_calls), 1)

        # Also test omitted path replay.
        first_nopath = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "material_checklist"},
            caller=caller(role="project"),
        )
        replay_nopath = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "material_checklist"},
            caller=caller(role="project"),
        )
        self.assertEqual(first_nopath.decision, DECISION_ACCEPTED)
        self.assertEqual(replay_nopath.decision, DECISION_DUPLICATE)
        self.assertEqual(len(self.backend.write_calls), 2)

    def test_wre15_existing_conflict_waiver_and_corrupt_wf_deliverables_fail_closed(self):
        # Conflicting path on existing ready deliverable.
        self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/v1.pdf"},
            caller=caller(),
        )
        conflict = self.entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/v2.pdf"},
            caller=caller(),
        )
        self.assertEqual(conflict.reasons, ("DELIVERABLE_ALREADY_READY_CONFLICT",))

        # Existing waived record MUST fail closed even if a matching ready entry precedes it.
        waived_backend = make_backend(deliverables={
            "PRJ-WF-001": [
                {"deliverable_id": "WFD-1", "project_id": "PRJ-WF-001", "stage": "executing",
                 "name": "construction_log", "status": "ready", "path": "synthetic://d3/PRJ-WF-001/v1.pdf"},
                {"deliverable_id": "WFD-2", "project_id": "PRJ-WF-001", "stage": "executing",
                 "name": "construction_log", "status": "waived"},
            ]
        })
        w_entry = WorkflowReadyEntryPoint(waived_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        waived_res = w_entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/v1.pdf"},
            caller=caller(),
        )
        self.assertEqual(waived_res.reasons, ("PRIOR_WAIVER_REQUIRES_REVIEW",))
        self.assertEqual(len(waived_backend.write_calls), 0)

        # Existing waived record omitting "stage" in stage-filtered wf_deliverables still fails closed!
        class OmittedStageBackend(SyntheticWorkflowBackend):
            def wf_deliverables(self, project_id: str, stage: str | None = None):
                return {
                    "project_id": project_id,
                    "items": [{"id": "WFD-NOSTAGE", "name": "construction_log", "status": "waived"}],
                }

        ns_entry = WorkflowReadyEntryPoint(
            OmittedStageBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}}),
            self.catalog,
            as_of=AS_OF,
            role_policy=candidate_policy(),
        )
        self.assertEqual(
            ns_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller()).reasons,
            ("PRIOR_WAIVER_REQUIRES_REVIEW",),
        )

        # Corrupt wf_capabilities() returns structured issues instead of raising TypeError.
        class BadCapsBackend(SyntheticWorkflowBackend):
            def wf_capabilities(self):
                return {"stages": None, "roles": ["sales"], "waiver_enabled": True, "allowlisted_tools": ["wf_deliverable_add"]}

        bad_caps_entry = WorkflowReadyEntryPoint(BadCapsBackend({}), self.catalog, as_of=AS_OF)
        issues = bad_caps_entry.verify_capabilities()
        self.assertIn("STAGE_SEQUENCE_MISMATCH", issues)
        self.assertIn("ROLE_VOCABULARY_MISMATCH", issues)
        self.assertIn("WAIVER_MUST_BE_DISABLED_BEFORE_DEC_03", issues)
        self.assertIn("LEGACY_UNSAFE_TOOL_ALLOWLISTED", issues)

        # Unknown status or mismatched project_id in wf_deliverables fails closed.
        corrupt_backend = make_backend(deliverables={
            "PRJ-WF-001": [
                {"deliverable_id": "WFD-9", "project_id": "PRJ-OTHER", "stage": "executing",
                 "name": "construction_log", "status": "ready"},
            ]
        })
        c_entry = WorkflowReadyEntryPoint(corrupt_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        self.assertEqual(
            c_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller()).reasons,
            ("BACKEND_READ_ERROR",),
        )

        err_entry = WorkflowReadyEntryPoint(
            make_backend(fail_deliverables=True), self.catalog, as_of=AS_OF, role_policy=candidate_policy()
        )
        self.assertEqual(
            err_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller()).reasons,
            ("BACKEND_READ_ERROR",),
        )

    def test_wre16_path_and_note_sanitization_and_audit_redaction(self):
        bad_paths = (
            "https://files.example.invalid/x.pdf",
            "synthetic://198.51.100.7/x.pdf",
            "synthetic://d3/198.51.100.7/x.pdf",
            "synthetic://d3/../secret.pdf",
            "synthetic://d3/./x.pdf",
            "synthetic://d3",
            "/srv/files/x.pdf",
            "file:///etc/passwd",
        )
        for ref in bad_paths:
            with self.subTest(path=ref):
                res = self.entry.register_ready(
                    {"project_id": "PRJ-WF-001", "name": "construction_log", "path": ref},
                    caller=caller(),
                )
                self.assertEqual(res.reasons, ("INVALID_PATH",))

        bad_notes = ("call 138 0013 8000", "a@example.invalid", "https://x.invalid", "line1\nline2", "x" * 201, 42)
        for note in bad_notes:
            with self.subTest(note=note):
                res = self.entry.register_ready(
                    {"project_id": "PRJ-WF-001", "name": "construction_log", "note": note},
                    caller=caller(),
                )
                self.assertTrue({"INVALID_NOTE", "NOTE_CONTAINS_CONTACT_OR_URL"} & set(res.reasons))

        ok = self.entry.register_ready(
            {
                "project_id": "PRJ-WF-001",
                "name": "construction_log",
                "path": "synthetic://d3/PRJ-WF-001/log.pdf",
                "note": "不可泄露到审计的备注",
            },
            caller=caller(),
        )
        self.assertEqual(ok.decision, DECISION_ACCEPTED)
        dumped = json.dumps([e.__dict__ for e in self.entry.audit_log], ensure_ascii=False, default=list)
        for forbidden in ("不可泄露到审计的备注", "synthetic://", "138 0013", "a@example.invalid", "https://"):
            self.assertNotIn(forbidden, dumped)

    def test_wre17_unserializable_cyclic_and_non_mapping_payloads_audit_and_exit(self):
        cyclic: dict = {}
        cyclic["self"] = cyclic
        mixed = {1: "a", "b": 2}
        bad_inputs = (
            ["not-a-mapping"],
            {"project_id": mixed, "name": "construction_log"},
            {"project_id": "PRJ-WF-001", "name": "construction_log", "note": cyclic},
            {"project_id": "PRJ-WF-001", "name": "construction_log", "note": mixed},
            {"project_id": "PRJ-WF-001", "name": "construction_log", 99: "non_str_key"},
        )
        for idx, payload in enumerate(bad_inputs, start=1):
            with self.subTest(idx=idx):
                res = self.entry.register_ready(payload, caller=caller())
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(len(self.entry.audit_log), idx)
        self.assertEqual(len(self.backend.write_calls), 0)
        self.assertTrue(verify_workflow_audit_chain(self.entry.audit_log))

    def test_wre18_mode_lock_refuses_readonly_confirmed_policy_and_non_synthetic_deps(self):
        with self.assertRaises(ExecutionModeError):
            WorkflowReadyEntryPoint(self.backend, self.catalog, as_of=AS_OF, mode=ExecutionMode.READONLY_VERIFIED)
        with self.assertRaises(ExecutionModeError):
            WorkflowReadyEntryPoint(self.backend, self.catalog, as_of=AS_OF, mode="SYNTHETIC_OFFLINE")
        confirmed = WorkflowRolePolicy(
            grants={"project": frozenset({("executing", "construction_log")})},
            confirmed=True,
        )
        with self.assertRaises(ExecutionModeError):
            WorkflowReadyEntryPoint(self.backend, self.catalog, as_of=AS_OF, role_policy=confirmed)
        live_catalog = WorkflowDeliverableCatalog(requirements=self.catalog.requirements, source="live_workflow_db")
        with self.assertRaises(ExecutionModeError):
            WorkflowReadyEntryPoint(self.backend, live_catalog, as_of=AS_OF)

        class LiveLikeBackend(SyntheticWorkflowBackend):
            source = "live_workflow_mcp"

        with self.assertRaises(ExecutionModeError):
            WorkflowReadyEntryPoint(LiveLikeBackend({}), self.catalog, as_of=AS_OF)

    def test_wre19_backend_write_error_fails_closed_with_audit(self):
        err_entry = WorkflowReadyEntryPoint(
            make_backend(fail_add=True), self.catalog, as_of=AS_OF, role_policy=candidate_policy()
        )
        res = err_entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("BACKEND_WRITE_ERROR",))
        self.assertEqual(len(err_entry.audit_log), 1)
        self.assertTrue(verify_workflow_audit_chain(err_entry.audit_log))

    def test_wre20_audit_chain_detects_tampering_reordering_truncation_and_forged_head(self):
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log", "status": "waived"}, caller=caller())
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "material_checklist"}, caller=caller())
        log = list(self.entry.audit_log)
        self.assertTrue(verify_workflow_audit_chain(log))
        self.assertFalse(verify_workflow_audit_chain([log[0], replace(log[1], decision=DECISION_ACCEPTED), log[2]]))
        self.assertFalse(verify_workflow_audit_chain([log[0], log[2], log[1]]))
        self.assertFalse(verify_workflow_audit_chain(log[1:]))
        forged_head = replace(log[0], caller_role="boss")
        forged_head = replace(forged_head, event_hash=_event_digest(_hashable_fields(forged_head)))
        self.assertFalse(verify_workflow_audit_chain([forged_head, log[1], log[2]]))

    def test_wre21_allowlist_safety_guard(self):
        safe = ["wf_project_get", "wf_deliverables", "wf_capabilities", CANDIDATE_READY_TOOL_NAME]
        self.assertEqual(validate_allowlist_safety(safe), ())
        self.assertEqual(
            validate_allowlist_safety(["wf_project_get", LEGACY_UNSAFE_TOOL_NAME]),
            ("WAIVER_EXPOSED_BEFORE_DEC_03:wf_deliverable_add",),
        )
        self.assertEqual(
            validate_allowlist_safety(["wf_deliverable_waive"]),
            ("WAIVER_EXPOSED_BEFORE_DEC_03:wf_deliverable_waive",),
        )
        self.assertEqual(
            validate_allowlist_safety(["wf_project_get\n"]),
            ("INVALID_TOOL_NAME_IN_ALLOWLIST",),
        )
        with self.assertRaises(TypeError):
            validate_allowlist_safety("wf_deliverable_add")  # type: ignore[arg-type]

    def test_wre22_inputs_not_mutated_and_write_calls_read_only(self):
        payload = {
            "project_id": "PRJ-WF-001",
            "name": "construction_log",
            "stage": "executing",
            "path": "synthetic://d3/PRJ-WF-001/log.pdf",
            "note": "合成回归",
        }
        snapshot = copy.deepcopy(payload)
        res = self.entry.register_ready(payload, caller=caller())
        self.assertEqual(res.decision, DECISION_ACCEPTED)
        self.assertEqual(payload, snapshot)
        with self.assertRaises(TypeError):
            self.backend.write_calls[0]["status"] = "waived"  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
