"""Synthetic regression suite for Track 1A candidate ready-only Workflow MCP entry point (WRE#01–30)."""
from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import sys
import threading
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
    DECISION_MANUAL_REVIEW,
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
    WorkflowAuditAnchor,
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
        self.assertIsNone(self.entry.audit_log[-1].project_id)

        err_entry = WorkflowReadyEntryPoint(
            make_backend(fail_project_get=True), self.catalog, as_of=AS_OF, role_policy=candidate_policy()
        )
        err = err_entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(err.reasons, ("BACKEND_READ_ERROR",))

    def test_wre10_closed_terminal_stage_rejected(self):
        class SpyClosedBackend(SyntheticWorkflowBackend):
            add_invoked = False

            def wf_deliverable_add(self, args):
                self.add_invoked = True
                return super().wf_deliverable_add(args)

        spy_backend = SpyClosedBackend({"PRJ-WF-CLOSED": {"project_id": "PRJ-WF-CLOSED", "stage": "closed"}})
        spy_entry = WorkflowReadyEntryPoint(spy_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        res = spy_entry.register_ready(
            {"project_id": "PRJ-WF-CLOSED", "name": "construction_log"},
            caller=caller(),
        )
        self.assertEqual(res.decision, DECISION_REJECTED)
        self.assertEqual(res.reasons, ("PROJECT_CLOSED",))
        self.assertFalse(spy_backend.add_invoked)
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

    def test_wre20_audit_chain_detects_tampering_reordering_head_truncation_and_forged_head(self):
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log", "status": "waived"}, caller=caller())
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "material_checklist"}, caller=caller())
        log, anchor = self.entry.audit_snapshot()
        self.assertTrue(verify_workflow_audit_chain(log))
        self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))
        self.assertFalse(verify_workflow_audit_chain([log[0], replace(log[1], decision=DECISION_ACCEPTED), log[2]]))
        self.assertFalse(verify_workflow_audit_chain([log[0], log[2], log[1]]))
        self.assertFalse(verify_workflow_audit_chain(log[1:]))
        forged_head = replace(log[0], caller_role="boss")
        forged_head = replace(forged_head, event_hash=_event_digest(_hashable_fields(forged_head)))
        self.assertFalse(verify_workflow_audit_chain([forged_head, log[1], log[2]]))

    def test_wre21_allowlist_safety_guard_always_excludes_legacy_mixed_tool(self):
        safe = ["wf_project_get", "wf_deliverables", "wf_capabilities", CANDIDATE_READY_TOOL_NAME]
        self.assertEqual(validate_allowlist_safety(safe), ())
        # Legacy mixed wf_deliverable_add is ALWAYS forbidden, both before and after DEC-03.
        self.assertEqual(
            validate_allowlist_safety(["wf_project_get", LEGACY_UNSAFE_TOOL_NAME]),
            ("LEGACY_UNSAFE_TOOL_FORBIDDEN:wf_deliverable_add",),
        )
        self.assertEqual(
            validate_allowlist_safety(
                ["wf_project_get", LEGACY_UNSAFE_TOOL_NAME],
                dec03_waiver_authorized=True,
            ),
            ("LEGACY_UNSAFE_TOOL_FORBIDDEN:wf_deliverable_add",),
        )
        self.assertEqual(
            validate_allowlist_safety(
                ["wf_project_get", "WF_DELIVERABLE_ADD"],
                dec03_waiver_authorized=True,
            ),
            ("LEGACY_UNSAFE_TOOL_FORBIDDEN:WF_DELIVERABLE_ADD",),
        )
        # Future dedicated waiver tool is governed by DEC-03 (blocked before, allowed only after).
        self.assertEqual(
            validate_allowlist_safety(["wf_deliverable_waive"], dec03_waiver_authorized=False),
            ("WAIVER_EXPOSED_BEFORE_DEC_03:wf_deliverable_waive",),
        )
        self.assertEqual(
            validate_allowlist_safety(
                safe + ["wf_deliverable_waive"],
                dec03_waiver_authorized=True,
            ),
            (),
        )
        self.assertEqual(
            validate_allowlist_safety(
                [LEGACY_UNSAFE_TOOL_NAME, "wf_deliverable_waive"],
                dec03_waiver_authorized=False,
            ),
            (
                "LEGACY_UNSAFE_TOOL_FORBIDDEN:wf_deliverable_add",
                "WAIVER_EXPOSED_BEFORE_DEC_03:wf_deliverable_waive",
            ),
        )
        self.assertEqual(
            validate_allowlist_safety(
                [LEGACY_UNSAFE_TOOL_NAME, "wf_deliverable_waive"],
                dec03_waiver_authorized=True,
            ),
            ("LEGACY_UNSAFE_TOOL_FORBIDDEN:wf_deliverable_add",),
        )
        self.assertEqual(
            validate_allowlist_safety(["wf_project_get\n"]),
            ("INVALID_TOOL_NAME_IN_ALLOWLIST",),
        )
        with self.assertRaises(TypeError):
            validate_allowlist_safety("wf_deliverable_add")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            validate_allowlist_safety(safe, dec03_waiver_authorized="yes")  # type: ignore[arg-type]

        # verify_capabilities also rejects uppercase legacy tool, waiver tools, and unhashable entries.
        class MixedCaseAllowCapsBackend(SyntheticWorkflowBackend):
            def wf_capabilities(self):
                return {
                    "stages": list(WORKFLOW_STAGES),
                    "roles": [{"bad": "unhashable"}],
                    "readonly_tools": ["wf_deliverables", 123],
                    "waiver_enabled": False,
                    "allowlisted_tools": ["WF_DELIVERABLE_ADD", "wf_deliverable_waive"],
                }

        issues = WorkflowReadyEntryPoint(MixedCaseAllowCapsBackend({}), self.catalog, as_of=AS_OF).verify_capabilities()
        self.assertIn("ROLE_VOCABULARY_MISMATCH", issues)
        self.assertIn("MISSING_READONLY_TOOLS", issues)
        self.assertIn("LEGACY_UNSAFE_TOOL_ALLOWLISTED", issues)
        self.assertIn("WAIVER_MUST_BE_DISABLED_BEFORE_DEC_03", issues)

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

    def test_wre23_atomic_backend_stage_transition_and_concurrent_waiver_blocked(self):
        # Project transitions executing -> acceptance between wf_deliverables and wf_deliverable_add.
        class StageTransitionBackend(SyntheticWorkflowBackend):
            def __init__(self, *args, next_stage: str, **kwargs):
                super().__init__(*args, **kwargs)
                self._next_stage = next_stage

            def wf_deliverables(self, project_id: str, stage: str | None = None):
                resp = super().wf_deliverables(project_id, stage=stage)
                self.set_project_stage(project_id, self._next_stage)
                return resp

        for next_stage, expected_reason in (
            ("acceptance", "STAGE_MISMATCH"),
            ("closed", "PROJECT_CLOSED"),
        ):
            with self.subTest(next_stage=next_stage):
                backend = StageTransitionBackend(
                    {"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}},
                    next_stage=next_stage,
                )
                entry = WorkflowReadyEntryPoint(backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                res = entry.register_ready(
                    {"project_id": "PRJ-WF-001", "name": "construction_log"},
                    caller=caller(),
                )
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(res.reasons, (expected_reason,))
                self.assertEqual(len(backend.write_calls), 0)
                self.assertEqual(backend.wf_deliverables("PRJ-WF-001")["items"], [])
                log, anchor = entry.audit_snapshot()
                self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))

        # Concurrent waiver inserted between wf_deliverables and wf_deliverable_add is caught atomically.
        class ConcurrentWaiverBackend(SyntheticWorkflowBackend):
            def wf_deliverables(self, project_id: str, stage: str | None = None):
                resp = super().wf_deliverables(project_id, stage=stage)
                with self._lock:
                    self._deliverables.setdefault(project_id, []).append({
                        "deliverable_id": "WFD-WAIVED-RACE",
                        "project_id": project_id,
                        "stage": "executing",
                        "name": "construction_log",
                        "status": "waived",
                    })
                return resp

        w_backend = ConcurrentWaiverBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
        w_entry = WorkflowReadyEntryPoint(w_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        w_res = w_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
        self.assertEqual(w_res.decision, DECISION_REJECTED)
        self.assertEqual(w_res.reasons, ("PRIOR_WAIVER_REQUIRES_REVIEW",))
        self.assertEqual(len(w_backend.write_calls), 0)

        # Direct backend call enforces stage & uniqueness atomically without entry-point pre-checks.
        direct = make_backend()
        stale = direct.wf_deliverable_add({
            "project_id": "PRJ-WF-001",
            "name": "construction_log",
            "role": "project",
            "stage": "acceptance",
            "status": "ready",
        })
        self.assertFalse(stale["ok"])
        self.assertIs(stale["committed"], False)
        self.assertEqual(stale["outcome"], "STAGE_MISMATCH")
        self.assertEqual(len(direct.write_calls), 0)

    def test_wre24_concurrent_same_key_writes_once_and_conflicting_path_rejected(self):
        # 4 threads synchronized after wf_deliverables all race into wf_deliverable_add with identical key.
        workers = 4
        barrier = threading.Barrier(workers)

        class BarrierBackend(SyntheticWorkflowBackend):
            barrier_active = True

            def wf_deliverables(self, project_id: str, stage: str | None = None):
                resp = super().wf_deliverables(project_id, stage=stage)
                if self.barrier_active:
                    barrier.wait(timeout=5.0)
                return resp

        backend = BarrierBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
        # Share the same backend across two separate entry-point instances to prove uniqueness lives in backend.
        entries = (
            WorkflowReadyEntryPoint(backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy()),
            WorkflowReadyEntryPoint(backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy()),
        )
        results: list = [None] * workers
        errors: list[BaseException] = []

        def worker(idx: int) -> None:
            try:
                results[idx] = entries[idx % 2].register_ready(
                    {
                        "project_id": "PRJ-WF-001",
                        "name": "construction_log",
                        "path": "synthetic://d3/PRJ-WF-001/log.pdf",
                    },
                    caller=caller(role="project", actor_id=f"actor-race-{idx:02d}"),
                )
            except BaseException as exc:  # pragma: no cover - fail test loudly
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)
        backend.barrier_active = False

        self.assertEqual(errors, [])
        decisions = [r.decision for r in results]
        self.assertEqual(decisions.count(DECISION_ACCEPTED), 1)
        self.assertEqual(decisions.count(DECISION_DUPLICATE), workers - 1)
        ids = {r.deliverable_id for r in results}
        self.assertEqual(len(ids), 1)
        self.assertIsNotNone(next(iter(ids)))
        self.assertEqual(len(backend.write_calls), 1)
        self.assertEqual(len(backend.wf_deliverables("PRJ-WF-001", stage="executing")["items"]), 1)
        for ep in entries:
            log, anchor = ep.audit_snapshot()
            self.assertEqual(len(log), workers // 2)
            self.assertEqual(anchor.count, workers // 2)
            self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))

        # 2 threads racing on same key with conflicting paths -> 1 ACCEPTED, 1 REJECTED conflict, 1 write.
        conflict_barrier = threading.Barrier(2)

        class ConflictBarrierBackend(SyntheticWorkflowBackend):
            def wf_deliverables(self, project_id: str, stage: str | None = None):
                resp = super().wf_deliverables(project_id, stage=stage)
                conflict_barrier.wait(timeout=5.0)
                return resp

        c_backend = ConflictBarrierBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
        c_entry = WorkflowReadyEntryPoint(c_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        c_results: list = [None, None]

        def c_worker(idx: int, path: str) -> None:
            c_results[idx] = c_entry.register_ready(
                {"project_id": "PRJ-WF-001", "name": "construction_log", "path": path},
                caller=caller(role="project", actor_id=f"actor-cf-{idx:02d}"),
            )

        t1 = threading.Thread(target=c_worker, args=(0, "synthetic://d3/PRJ-WF-001/v1.pdf"))
        t2 = threading.Thread(target=c_worker, args=(1, "synthetic://d3/PRJ-WF-001/v2.pdf"))
        t1.start()
        t2.start()
        t1.join(timeout=5.0)
        t2.join(timeout=5.0)

        c_decisions = sorted(r.decision for r in c_results)
        self.assertEqual(c_decisions, [DECISION_ACCEPTED, DECISION_REJECTED])
        rejected = [r for r in c_results if r.decision == DECISION_REJECTED][0]
        self.assertEqual(rejected.reasons, ("DELIVERABLE_ALREADY_READY_CONFLICT",))
        self.assertEqual(len(c_backend.write_calls), 1)
        c_log, c_anchor = c_entry.audit_snapshot()
        self.assertTrue(verify_workflow_audit_chain(c_log, expected_anchor=c_anchor))

    def test_wre25_read_failure_envelopes_block_writes(self):
        project_failure_envelopes = (
            {"ok": False, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"ok": None, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"success": False, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"isError": True, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"is_error": True, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"status": "FAILED", "project_id": "PRJ-WF-001", "stage": "executing"},
            {"status": "error", "project_id": "PRJ-WF-001", "stage": "executing"},
            {"status": 500, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"status": None, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"code": 100400, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"code": "ERROR", "project_id": "PRJ-WF-001", "stage": "executing"},
            {"code": False, "project_id": "PRJ-WF-001", "stage": "executing"},
            {"error_code": "DB_DOWN", "project_id": "PRJ-WF-001", "stage": "executing"},
            {"error_message": "backend down", "project_id": "PRJ-WF-001", "stage": "executing"},
            {"errors": ["read failed"], "project_id": "PRJ-WF-001", "stage": "executing"},
        )
        for idx, env in enumerate(project_failure_envelopes):
            with self.subTest(phase="wf_project_get", idx=idx, env=env):
                class BadProjectEnvelopeBackend(SyntheticWorkflowBackend):
                    def wf_project_get(self, project_id: str, _env=env):
                        return dict(_env)

                backend = BadProjectEnvelopeBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
                entry = WorkflowReadyEntryPoint(backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                res = entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(res.reasons, ("BACKEND_READ_ERROR",))
                self.assertEqual(len(backend.write_calls), 0)
                self.assertEqual(len(entry.audit_log), 1)

        deliverables_failure_envelopes = (
            {"ok": False, "project_id": "PRJ-WF-001", "items": []},
            {"success": False, "project_id": "PRJ-WF-001", "items": []},
            {"isError": True, "project_id": "PRJ-WF-001", "items": []},
            {"is_error": True, "project_id": "PRJ-WF-001", "items": []},
            {"status": "FAILED", "project_id": "PRJ-WF-001", "items": []},
            {"code": 100400, "project_id": "PRJ-WF-001", "items": []},
            {"code": "500", "project_id": "PRJ-WF-001", "items": []},
            {"error_code": "QUERY_FAILED", "project_id": "PRJ-WF-001", "items": []},
            {"errors": ["timeout"], "project_id": "PRJ-WF-001", "items": []},
            {"project_id": "PRJ-WF-001", "truncated": True, "items": []},
            {"project_id": "PRJ-WF-001", "truncated": "true", "items": []},
            {"project_id": "PRJ-WF-001", "has_more": True, "items": []},
            {"project_id": "PRJ-WF-001", "incomplete": True, "items": []},
            {"project_id": "PRJ-WF-001", "items": [{"error": "partial_item_failure"}]},
            {"project_id": "PRJ-WF-001", "items": [{"ok": False, "name": "other_doc", "status": "ready"}]},
        )
        for idx, env in enumerate(deliverables_failure_envelopes):
            with self.subTest(phase="wf_deliverables", idx=idx, env=env):
                class BadDeliverablesEnvelopeBackend(SyntheticWorkflowBackend):
                    def wf_deliverables(self, project_id: str, stage: str | None = None, _env=env):
                        return copy.deepcopy(_env)

                backend = BadDeliverablesEnvelopeBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
                entry = WorkflowReadyEntryPoint(backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                res = entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(res.decision, DECISION_REJECTED)
                self.assertEqual(res.reasons, ("BACKEND_READ_ERROR",))
                self.assertEqual(len(backend.write_calls), 0)
                self.assertEqual(len(entry.audit_log), 1)

    def test_wre26_read_exceptions_and_uncertain_writes_structured_audited_no_blind_retry(self):
        # 1. Read exceptions return structured REJECTED + audit and never leak raw exception text.
        class RaisingProjectGetBackend(SyntheticWorkflowBackend):
            def wf_project_get(self, project_id: str):
                raise TimeoutError("internal-db-secret-host-198.51.100.99")

        p_backend = RaisingProjectGetBackend({})
        p_entry = WorkflowReadyEntryPoint(p_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        p_res = p_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
        self.assertEqual(p_res.decision, DECISION_REJECTED)
        self.assertEqual(p_res.reasons, ("BACKEND_READ_ERROR",))
        self.assertEqual(len(p_backend.write_calls), 0)
        self.assertEqual(len(p_entry.audit_log), 1)
        self.assertNotIn("198.51.100.99", json.dumps([e.__dict__ for e in p_entry.audit_log], default=list))
        self.assertTrue(verify_workflow_audit_chain(p_entry.audit_log, expected_anchor=p_entry.audit_anchor))

        class RaisingDeliverablesBackend(SyntheticWorkflowBackend):
            def wf_deliverables(self, project_id: str, stage: str | None = None):
                raise ConnectionError("connection reset by peer")

        d_backend = RaisingDeliverablesBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
        d_entry = WorkflowReadyEntryPoint(d_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        d_res = d_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
        self.assertEqual(d_res.decision, DECISION_REJECTED)
        self.assertEqual(d_res.reasons, ("BACKEND_READ_ERROR",))
        self.assertEqual(len(d_backend.write_calls), 0)
        self.assertEqual(len(d_entry.audit_log), 1)
        self.assertTrue(verify_workflow_audit_chain(d_entry.audit_log, expected_anchor=d_entry.audit_anchor))

        class RaisingCapsBackend(SyntheticWorkflowBackend):
            def wf_capabilities(self):
                raise RuntimeError("caps crashed")

        self.assertEqual(
            WorkflowReadyEntryPoint(RaisingCapsBackend({}), self.catalog, as_of=AS_OF).verify_capabilities(),
            ("CAPABILITIES_READ_ERROR",),
        )

        # 2. Write-then-crash exception: returns MANUAL_REVIEW + BACKEND_WRITE_UNCERTAIN + audit, NO blind retry!
        class WriteThenCrashBackend(SyntheticWorkflowBackend):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.add_attempts = 0

            def wf_deliverable_add(self, args):
                self.add_attempts += 1
                super().wf_deliverable_add(args)
                raise TimeoutError("response lost after DB commit")

        wtc_backend = WriteThenCrashBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
        wtc_entry = WorkflowReadyEntryPoint(wtc_backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
        wtc_res = wtc_entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/log.pdf"},
            caller=caller(),
        )
        self.assertEqual(wtc_res.decision, DECISION_MANUAL_REVIEW)
        self.assertEqual(wtc_res.reasons, ("BACKEND_WRITE_UNCERTAIN",))
        self.assertTrue(any("核实" in m and "盲目重试" in m for m in wtc_res.messages))
        self.assertIsNone(wtc_res.deliverable_id)
        self.assertIsNone(wtc_res.status)
        self.assertEqual(wtc_backend.add_attempts, 1)
        self.assertEqual(len(wtc_entry.audit_log), 1)
        self.assertEqual(wtc_entry.audit_log[0].decision, DECISION_MANUAL_REVIEW)
        self.assertEqual(wtc_entry.audit_log[0].reasons, ("BACKEND_WRITE_UNCERTAIN",))
        self.assertTrue(verify_workflow_audit_chain(wtc_entry.audit_log, expected_anchor=wtc_entry.audit_anchor))

        # After operator reconciles / replays identical path, wf_deliverables sees committed row -> DUPLICATE, 0 new writes.
        reconciled = wtc_entry.register_ready(
            {"project_id": "PRJ-WF-001", "name": "construction_log", "path": "synthetic://d3/PRJ-WF-001/log.pdf"},
            caller=caller(),
        )
        self.assertEqual(reconciled.decision, DECISION_DUPLICATE)
        self.assertEqual(wtc_backend.add_attempts, 1)
        self.assertEqual(len(wtc_backend.write_calls), 1)

        # 3. Ambiguous / malformed write responses (lacking explicit committed=False proof) -> MANUAL_REVIEW.
        ambiguous_responses = (
            None,
            "not-a-mapping",
            {"error": "gateway_timeout"},
            {"ok": False, "error": "upstream_504"},
            {"ok": False, "committed": True, "error": "post_commit_hook_failed"},
            {"ok": True, "committed": False, "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "status": "ready"},
            {"ok": True, "deliverable_id": "WFD-1\n", "status": "ready"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "waived"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "outcome": "UNKNOWN"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "project_id": "PRJ-OTHER"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "stage": "acceptance"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "name": "other_doc"},
            {"deliverable_id": "WFD-1", "status": "ready"},
        )
        for idx, resp in enumerate(ambiguous_responses):
            with self.subTest(idx=idx, resp=resp):
                class AmbiguousWriteBackend(SyntheticWorkflowBackend):
                    def __init__(self, *args, _resp=resp, **kwargs):
                        super().__init__(*args, **kwargs)
                        self._resp = _resp
                        self.add_attempts = 0

                    def wf_deliverable_add(self, args):
                        self.add_attempts += 1
                        return self._resp

                ab = AmbiguousWriteBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
                ae = WorkflowReadyEntryPoint(ab, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                ares = ae.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(ares.decision, DECISION_MANUAL_REVIEW)
                self.assertEqual(ares.reasons, ("BACKEND_WRITE_UNCERTAIN",))
                self.assertEqual(ab.add_attempts, 1)
                self.assertEqual(len(ae.audit_log), 1)
                self.assertTrue(verify_workflow_audit_chain(ae.audit_log, expected_anchor=ae.audit_anchor))

    def test_wre27_audit_anchor_detects_tail_truncation_erasure_and_tail_fork(self):
        # Empty log matches genesis anchor and rejects wrong anchors.
        empty_log, empty_anchor = self.entry.audit_snapshot()
        self.assertEqual(empty_anchor, WorkflowAuditAnchor(count=0, head_hash=GENESIS_HASH))
        self.assertTrue(verify_workflow_audit_chain(empty_log, expected_anchor=empty_anchor))
        self.assertFalse(verify_workflow_audit_chain(empty_log, expected_anchor=WorkflowAuditAnchor(count=1, head_hash=GENESIS_HASH)))
        self.assertFalse(verify_workflow_audit_chain(empty_log, expected_anchor=WorkflowAuditAnchor(count=True, head_hash=GENESIS_HASH)))  # type: ignore[arg-type]
        self.assertFalse(verify_workflow_audit_chain(empty_log, expected_anchor="not-an-anchor"))  # type: ignore[arg-type]

        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log", "status": "waived"}, caller=caller())
        self.entry.register_ready({"project_id": "PRJ-WF-001", "name": "material_checklist"}, caller=caller())
        log, trusted_anchor = self.entry.audit_snapshot()
        self.assertEqual(trusted_anchor.count, 3)
        self.assertEqual(trusted_anchor.head_hash, log[-1].event_hash)
        self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=trusted_anchor))

        # Prefix-only verification without expected_anchor explicitly passes on tail-truncated prefix,
        # while verifying against the independent trusted anchor rejects tail truncation and erasure.
        self.assertTrue(verify_workflow_audit_chain(log[:-1]))
        self.assertFalse(verify_workflow_audit_chain(log[:-1], expected_anchor=trusted_anchor))
        self.assertFalse(verify_workflow_audit_chain(log[:1], expected_anchor=trusted_anchor))
        self.assertFalse(verify_workflow_audit_chain([], expected_anchor=trusted_anchor))

        # Validly re-hashed tail replacement (tail fork) is caught by the independent trusted anchor.
        forged_tail = replace(log[2], caller_role="boss")
        forged_tail = replace(forged_tail, event_hash=_event_digest(_hashable_fields(forged_tail)))
        forked_log = [log[0], log[1], forged_tail]
        self.assertTrue(verify_workflow_audit_chain(forked_log))
        self.assertFalse(verify_workflow_audit_chain(forked_log, expected_anchor=trusted_anchor))

        # Extra appended validly-hashed event beyond anchor is also rejected.
        extra_ev = replace(log[2], seq=3, prev_hash=log[2].event_hash)
        extra_ev = replace(extra_ev, event_hash=_event_digest(_hashable_fields(extra_ev)))
        self.assertFalse(verify_workflow_audit_chain(list(log) + [extra_ev], expected_anchor=trusted_anchor))

    def test_wre28_malformed_or_contradictory_write_receipts_return_manual_review(self):
        # 1. Invalid `committed` types, explicit `outcome: None`, padded ID, or path mismatches -> MANUAL_REVIEW + audit.
        req_with_path = {
            "project_id": "PRJ-WF-001",
            "name": "construction_log",
            "path": "synthetic://d3/PRJ-WF-001/v1.pdf",
        }
        bad_receipts_with_path = (
            {"ok": True, "committed": False, "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "committed": None, "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "committed": "true", "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "committed": "false", "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "committed": 1, "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "committed": 0, "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "committed": [], "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "outcome": None, "deliverable_id": "WFD-1", "status": "ready"},
            {"ok": True, "deliverable_id": " WFD-1 ", "status": "ready"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "path": "synthetic://d3/PRJ-WF-001/v2.pdf"},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "path": None},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "path": ""},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "path": 123},
            {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "path": "synthetic://d3/PRJ-WF-001/v1.pdf\n"},
        )
        for idx, receipt in enumerate(bad_receipts_with_path):
            with self.subTest(case="with_path_bad", idx=idx, receipt=receipt):
                class CustomReceiptBackend(SyntheticWorkflowBackend):
                    def __init__(self, *args, _receipt=receipt, **kwargs):
                        super().__init__(*args, **kwargs)
                        self._receipt = _receipt
                        self.add_attempts = 0

                    def wf_deliverable_add(self, args):
                        self.add_attempts += 1
                        return dict(self._receipt)

                b = CustomReceiptBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
                e = WorkflowReadyEntryPoint(b, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                r = e.register_ready(req_with_path, caller=caller())
                self.assertEqual(r.decision, DECISION_MANUAL_REVIEW)
                self.assertEqual(r.reasons, ("BACKEND_WRITE_UNCERTAIN",))
                self.assertIsNone(r.deliverable_id)
                self.assertIsNone(r.status)
                self.assertEqual(b.add_attempts, 1)
                log, anchor = e.audit_snapshot()
                self.assertEqual(len(log), 1)
                self.assertEqual(log[0].decision, DECISION_MANUAL_REVIEW)
                self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))

        # 2. Request omitting `path` rejects echoed non-empty or non-string `path`, but accepts omitted/None/"".
        req_no_path = {"project_id": "PRJ-WF-001", "name": "construction_log"}
        for idx, bad_path in enumerate(("synthetic://d3/PRJ-WF-001/injected.pdf", "   ", 123, False)):
            with self.subTest(case="no_path_bad_echo", idx=idx, bad_path=bad_path):
                class EchoPathBackend(SyntheticWorkflowBackend):
                    def wf_deliverable_add(self, args, _p=bad_path):
                        return {"ok": True, "deliverable_id": "WFD-1", "status": "ready", "path": _p}

                b = EchoPathBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
                e = WorkflowReadyEntryPoint(b, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                r = e.register_ready(req_no_path, caller=caller())
                self.assertEqual(r.decision, DECISION_MANUAL_REVIEW)
                self.assertEqual(r.reasons, ("BACKEND_WRITE_UNCERTAIN",))
                log, anchor = e.audit_snapshot()
                self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))

        # 3. Valid strict receipts: committed=True + matching path echo, and omitted outcome.
        for idx, (req, good_receipt) in enumerate((
            (
                req_with_path,
                {
                    "ok": True,
                    "committed": True,
                    "outcome": DECISION_ACCEPTED,
                    "deliverable_id": "WFD-OK-1",
                    "status": "ready",
                    "path": "synthetic://d3/PRJ-WF-001/v1.pdf",
                },
            ),
            (
                req_no_path,
                {"ok": True, "committed": True, "deliverable_id": "WFD-OK-2", "status": "ready", "path": None},
            ),
            (
                req_no_path,
                {"ok": True, "deliverable_id": "WFD-OK-3", "status": "ready", "path": ""},
            ),
        )):
            with self.subTest(case="valid_receipt", idx=idx):
                class GoodReceiptBackend(SyntheticWorkflowBackend):
                    def wf_deliverable_add(self, args, _r=good_receipt):
                        return dict(_r)

                b = GoodReceiptBackend({"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}})
                e = WorkflowReadyEntryPoint(b, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                r = e.register_ready(req, caller=caller())
                self.assertEqual(r.decision, DECISION_ACCEPTED)
                self.assertEqual(r.deliverable_id, good_receipt["deliverable_id"])
                self.assertEqual(r.status, FIXED_STATUS)

    def test_wre29_missing_or_corrupt_ready_deliverable_id_fails_closed_consistently_on_both_paths(self):
        base_item = {"project_id": "PRJ-WF-001", "stage": "executing", "name": "construction_log", "status": "ready"}
        invalid_item_sets = (
            [dict(base_item)],
            [dict(base_item, deliverable_id=None, id="WFD-1")],
            [dict(base_item, deliverable_id="")],
            [dict(base_item, deliverable_id="   ")],
            [dict(base_item, deliverable_id=" WFD-1 ")],
            [dict(base_item, deliverable_id="WFD-1\n")],
            [dict(base_item, deliverable_id=123)],
            [dict(base_item, id="WFD-1\t")],
            [dict(base_item, deliverable_id="WFD-1", id="WFD-2")],
            [dict(base_item, deliverable_id="WFD-1"), dict(base_item, deliverable_id="WFD-2")],
        )

        for idx, items in enumerate(invalid_item_sets):
            # Path A: read-only pre-check (`wf_deliverables`) hits ready record with invalid/missing ID -> REJECTED, 0 writes.
            with self.subTest(path="readonly_precheck", idx=idx, items=items):
                b = make_backend(deliverables={"PRJ-WF-001": copy.deepcopy(items)})
                e = WorkflowReadyEntryPoint(b, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                r = e.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(r.decision, DECISION_REJECTED)
                self.assertEqual(r.reasons, ("BACKEND_READ_ERROR",))
                self.assertIsNone(r.deliverable_id)
                self.assertIsNone(r.status)
                self.assertEqual(len(b.write_calls), 0)
                log, anchor = e.audit_snapshot()
                self.assertEqual(len(log), 1)
                self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))

            # Path B: atomic backend path (simulating concurrent race bypassing pre-read) -> same BACKEND_READ_ERROR, 0 writes.
            with self.subTest(path="atomic_backend", idx=idx, items=items):
                class StaleReadRaceBackend(SyntheticWorkflowBackend):
                    def wf_deliverables(self, project_id: str, stage: str | None = None):
                        return {"project_id": project_id, "items": []}

                rb = StaleReadRaceBackend(
                    {"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}},
                    deliverables={"PRJ-WF-001": copy.deepcopy(items)},
                )
                re_entry = WorkflowReadyEntryPoint(rb, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                rr = re_entry.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(rr.decision, DECISION_REJECTED)
                self.assertEqual(rr.reasons, ("BACKEND_READ_ERROR",))
                self.assertIsNone(rr.deliverable_id)
                self.assertIsNone(rr.status)
                self.assertEqual(len(rb.write_calls), 0)
                log, anchor = re_entry.audit_snapshot()
                self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))

        # Valid `id`-only and consistent `(deliverable_id, id)` return DUPLICATE with exact ID on BOTH paths.
        for valid_item, expected_id in (
            (dict(base_item, id="WFD-ALT-01"), "WFD-ALT-01"),
            (dict(base_item, deliverable_id="WFD-BOTH-01", id="WFD-BOTH-01"), "WFD-BOTH-01"),
        ):
            with self.subTest(case="valid_both_paths", expected_id=expected_id):
                b1 = make_backend(deliverables={"PRJ-WF-001": [dict(valid_item)]})
                e1 = WorkflowReadyEntryPoint(b1, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                r1 = e1.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(r1.decision, DECISION_DUPLICATE)
                self.assertEqual(r1.deliverable_id, expected_id)
                self.assertEqual(len(b1.write_calls), 0)

                class RaceValidBackend(SyntheticWorkflowBackend):
                    def wf_deliverables(self, project_id: str, stage: str | None = None):
                        return {"project_id": project_id, "items": []}

                b2 = RaceValidBackend(
                    {"PRJ-WF-001": {"project_id": "PRJ-WF-001", "stage": "executing"}},
                    deliverables={"PRJ-WF-001": [dict(valid_item)]},
                )
                e2 = WorkflowReadyEntryPoint(b2, self.catalog, as_of=AS_OF, role_policy=candidate_policy())
                r2 = e2.register_ready({"project_id": "PRJ-WF-001", "name": "construction_log"}, caller=caller())
                self.assertEqual(r2.decision, DECISION_DUPLICATE)
                self.assertEqual(r2.deliverable_id, expected_id)
                self.assertEqual(len(b2.write_calls), 0)

    def test_wre30_synthetic_backend_avoids_seeded_id_collisions_and_reconciles_distinct_deliverables(self):
        seeded_deliverables = {
            "PRJ-WF-001": [
                {
                    "deliverable_id": "WFD-SYN-000001",
                    "project_id": "PRJ-WF-001",
                    "stage": "executing",
                    "name": "construction_log",
                    "status": "ready",
                    "path": "synthetic://d3/PRJ-WF-001/log.pdf",
                },
            ],
            "PRJ-WF-002": [
                {
                    "id": "WFD-SYN-000002",
                    "project_id": "PRJ-WF-002",
                    "stage": "acceptance",
                    "name": "test_report",
                    "status": "ready",
                    "path": "synthetic://d3/PRJ-WF-002/test.pdf",
                },
            ],
        }
        backend = make_backend(deliverables=seeded_deliverables)
        entry = WorkflowReadyEntryPoint(backend, self.catalog, as_of=AS_OF, role_policy=candidate_policy())

        # Registering a new deliverable on PRJ-WF-001 must skip pre-seeded WFD-SYN-000001 and WFD-SYN-000002.
        res_mat = entry.register_ready(
            {
                "project_id": "PRJ-WF-001",
                "name": "material_checklist",
                "path": "synthetic://d3/PRJ-WF-001/mat.pdf",
            },
            caller=caller(role="project"),
        )
        self.assertEqual(res_mat.decision, DECISION_ACCEPTED)
        self.assertEqual(res_mat.deliverable_id, "WFD-SYN-000003")

        # Registering a new deliverable on PRJ-WF-002 gets the next unused ID WFD-SYN-000004.
        res_acc = entry.register_ready(
            {
                "project_id": "PRJ-WF-002",
                "name": "acceptance_certificate",
                "path": "synthetic://d3/PRJ-WF-002/acc.pdf",
            },
            caller=caller(role="project"),
        )
        self.assertEqual(res_acc.decision, DECISION_ACCEPTED)
        self.assertEqual(res_acc.deliverable_id, "WFD-SYN-000004")

        # Even if a later record with WFD-SYN-000005 is injected directly into backend state, next allocation skips it.
        with backend._lock:
            backend._projects["PRJ-WF-003"] = {"project_id": "PRJ-WF-003", "stage": "executing"}
            backend._deliverables.setdefault("PRJ-WF-003", []).append({
                "deliverable_id": "WFD-SYN-000005",
                "project_id": "PRJ-WF-003",
                "stage": "executing",
                "name": "construction_log",
                "status": "ready",
            })
        res_p3 = entry.register_ready(
            {"project_id": "PRJ-WF-003", "name": "material_checklist"},
            caller=caller(role="project"),
        )
        self.assertEqual(res_p3.decision, DECISION_ACCEPTED)
        self.assertEqual(res_p3.deliverable_id, "WFD-SYN-000006")

        # Reconcile distinct deliverables via replay and wf_deliverables: every deliverable keeps its own unique ID.
        dup_log = entry.register_ready(
            {
                "project_id": "PRJ-WF-001",
                "name": "construction_log",
                "path": "synthetic://d3/PRJ-WF-001/log.pdf",
            },
            caller=caller(role="project"),
        )
        dup_mat = entry.register_ready(
            {
                "project_id": "PRJ-WF-001",
                "name": "material_checklist",
                "path": "synthetic://d3/PRJ-WF-001/mat.pdf",
            },
            caller=caller(role="project"),
        )
        self.assertEqual(dup_log.decision, DECISION_DUPLICATE)
        self.assertEqual(dup_log.deliverable_id, "WFD-SYN-000001")
        self.assertEqual(dup_mat.decision, DECISION_DUPLICATE)
        self.assertEqual(dup_mat.deliverable_id, "WFD-SYN-000003")
        self.assertNotEqual(dup_log.deliverable_id, dup_mat.deliverable_id)

        p1_items = backend.wf_deliverables("PRJ-WF-001", stage="executing")["items"]
        p2_items = backend.wf_deliverables("PRJ-WF-002", stage="acceptance")["items"]
        p3_items = backend.wf_deliverables("PRJ-WF-003", stage="executing")["items"]
        p1_by_name = {i["name"]: i.get("deliverable_id") or i.get("id") for i in p1_items}
        p2_by_name = {i["name"]: i.get("deliverable_id") or i.get("id") for i in p2_items}
        p3_by_name = {i["name"]: i.get("deliverable_id") or i.get("id") for i in p3_items}
        self.assertEqual(p1_by_name, {"construction_log": "WFD-SYN-000001", "material_checklist": "WFD-SYN-000003"})
        self.assertEqual(p2_by_name, {"test_report": "WFD-SYN-000002", "acceptance_certificate": "WFD-SYN-000004"})
        self.assertEqual(p3_by_name, {"construction_log": "WFD-SYN-000005", "material_checklist": "WFD-SYN-000006"})
        all_ids = list(p1_by_name.values()) + list(p2_by_name.values()) + list(p3_by_name.values())
        self.assertEqual(len(all_ids), len(set(all_ids)))
        log, anchor = entry.audit_snapshot()
        self.assertTrue(verify_workflow_audit_chain(log, expected_anchor=anchor))


if __name__ == "__main__":
    unittest.main()
