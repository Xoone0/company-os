"""Unit and integration tests for C-HANDOVER-001, C-DELIVERY-001, and maintenance transition."""
from __future__ import annotations

import copy
from datetime import date
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import (
    CRM_FIELD_STATUS,
    REQUIRED_OTOBO_FIELDS,
    CordysCRMAdapter,
    CustomerDetail,
    CustomerPage,
    CustomerSummary,
    MockTransport,
    ReadonlyTransport,
    Response,
)
from adapters.crm_adapter import SOURCE_SYNTHETIC_FIXTURE, SYNTHETIC_MARKER
from handover_delivery_service import (
    DeliveryContractError,
    DeliveryLedger,
    HandoverContractError,
    assess_handover_for_delivery,
    parse_delivery_record,
    parse_handover_record,
)
from maintenance_service import (
    SOURCE_READONLY_VERIFIED,
    SOURCE_SYNTHETIC_CROSSWALK,
    Crosswalk,
    ExecutionMode,
    ExecutionModeError,
    MaintenanceContractError,
    TicketVocabularyMap,
    build_maintenance_report,
    build_maintenance_report_from_crm,
)

OTOBO_ADAPTER_PATH = (
    ROOT.parents[2] / "P07-after-sales-otobo" / "modules" / "otobo-adapter" / "otobo_adapter.py"
)


def load_otobo_module():
    spec = importlib.util.spec_from_file_location("p07_otobo_for_hd", OTOBO_ADAPTER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["p07_otobo_for_hd"] = mod
    spec.loader.exec_module(mod)
    return mod


def load_fixture(name: str) -> dict:
    return json.loads(
        (ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8")
    )


class HandoverDeliveryServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.otobo_mod = load_otobo_module()
        cls.Ticket = cls.otobo_mod.Ticket
        cls.as_of = date(2026, 10, 27)
        cls.handover_doc = load_fixture("d2_handover_records.json")
        cls.delivery_doc = load_fixture("d3_delivery_records.json")
        cls.crm_doc = load_fixture("crm_customer_list.json")
        cls.mapping_doc = load_fixture("mapping.json")
        cls.crosswalk_doc = load_fixture("crosswalk.json")

        crm_rows = [
            {"id": x["demo_crm_key"], "name": x.get("demo_crm_label")}
            for x in cls.crm_doc["items"]
        ]
        cls.page = CordysCRMAdapter().normalize_list_response({
            "_fixture_marker": SYNTHETIC_MARKER,
            "list": crm_rows,
            "total": cls.crm_doc["total"],
        })
        cls.crosswalk = Crosswalk.from_synthetic_fixture(cls.crosswalk_doc)
        cls.vocab = TicketVocabularyMap.from_synthetic_mapping(cls.mapping_doc)

    def test_01_handover_contract_validation_and_role_anonymization(self):
        rec = parse_handover_record(self.handover_doc["records"][0])
        self.assertEqual(rec.handover_id, "HO-FAKE-2026-001")
        self.assertEqual((rec.from_role, rec.to_role), ("Sales Agent", "Project Agent"))
        self.assertTrue(rec.maintenance_clause_present)

        # Reject unmarked, error envelope, personal role names, or integer bool spoofing
        unmarked = copy.deepcopy(self.handover_doc["records"][0])
        unmarked.pop("_fixture_marker")
        with self.assertRaisesRegex(HandoverContractError, "_fixture_marker"):
            parse_handover_record(unmarked)

        err_env = copy.deepcopy(self.handover_doc["records"][0])
        err_env["error"] = "upstream failed"
        with self.assertRaisesRegex(HandoverContractError, "error envelope"):
            parse_handover_record(err_env)

        bad_role = copy.deepcopy(self.handover_doc["records"][0])
        bad_role["from_role"] = "自然人张三"
        with self.assertRaisesRegex(HandoverContractError, "Sales Agent"):
            parse_handover_record(bad_role)

        bad_clause = copy.deepcopy(self.handover_doc["records"][0])
        bad_clause["maintenance_clause_present"] = 1
        with self.assertRaisesRegex(HandoverContractError, "bool or null"):
            parse_handover_record(bad_clause)

    def test_02_handover_gate_blocks_unsigned_or_unknown_customer_or_future_date(self):
        known = {"CRM-FAKE-01"}
        base = parse_handover_record(self.handover_doc["records"][0])
        ok = assess_handover_for_delivery(base, known_customer_ids=known, as_of=self.as_of)
        self.assertTrue(ok.eligible_for_delivery)
        self.assertEqual(ok.status, "APPROVED_FOR_DELIVERY")

        # Unknown customer (never match by name!)
        unknown_cust = assess_handover_for_delivery(base, known_customer_ids=set(), as_of=self.as_of)
        self.assertFalse(unknown_cust.eligible_for_delivery)
        self.assertEqual(unknown_cust.status, "MANUAL_REVIEW")

        # Unsigned contract
        raw_pending = copy.deepcopy(self.handover_doc["records"][0])
        raw_pending["contract_status"] = "pending_approval"
        pending = assess_handover_for_delivery(
            parse_handover_record(raw_pending), known_customer_ids=known, as_of=self.as_of
        )
        self.assertFalse(pending.eligible_for_delivery)
        self.assertIn("非 signed", pending.reasons[0])

        # Future or invalid signed_on
        for bad_date in ("2026-10-28", "tomorrow"):
            raw_bad = copy.deepcopy(self.handover_doc["records"][0])
            raw_bad["signed_on"] = bad_date
            res = assess_handover_for_delivery(
                parse_handover_record(raw_bad), known_customer_ids=known, as_of=self.as_of
            )
            self.assertFalse(res.eligible_for_delivery)

    def test_03_delivery_contract_and_cross_customer_conflict_rejection(self):
        d = parse_delivery_record(self.delivery_doc["records"][0])
        self.assertEqual(d.project_id, "PRJ-FAKE-2026-001")
        self.assertEqual(d.construction_ticket_refs, ("OTO-BUILD-FAKE-01",))

        bad_refs = copy.deepcopy(self.delivery_doc["records"][0])
        bad_refs["construction_ticket_refs"] = "OTO-BUILD-FAKE-01"
        with self.assertRaisesRegex(DeliveryContractError, "list of strings"):
            parse_delivery_record(bad_refs)

        # Cross-contract customer mismatch between C-HANDOVER-001 and C-DELIVERY-001
        h1 = parse_handover_record(self.handover_doc["records"][0])
        d_conflict_raw = copy.deepcopy(self.delivery_doc["records"][0])
        d_conflict_raw["crm_customer_id"] = "CRM-FAKE-02"
        d_conflict = parse_delivery_record(d_conflict_raw)
        with self.assertRaisesRegex(DeliveryContractError, "conflicts with handover"):
            DeliveryLedger.build(
                [h1], [d_conflict], known_customer_ids={"CRM-FAKE-01", "CRM-FAKE-02"}, as_of=self.as_of
            )

    def test_04_delivery_ledger_integrates_construction_quarantine_and_maintenance_window(self):
        handovers = [parse_handover_record(r) for r in self.handover_doc["records"]]
        deliveries = [parse_delivery_record(r) for r in self.delivery_doc["records"]]
        known_ids = {c.id for c in self.page.items}
        ledger = DeliveryLedger.build(
            handovers, deliveries, known_customer_ids=known_ids, as_of=self.as_of
        )
        # CRM-FAKE-01 is ACTIVE (2026-10-26..2027-10-25), CRM-FAKE-02 is EXPIRED (ended 2026-10-15)
        self.assertEqual(ledger.customer_contexts["CRM-FAKE-01"].window_status, "ACTIVE")
        self.assertEqual(ledger.customer_contexts["CRM-FAKE-02"].window_status, "EXPIRED")

        tickets = [
            # Construction ticket on CRM-FAKE-01 has overdue date 2026-10-20, must NOT trigger P1!
            self.Ticket("OTO-BUILD-FAKE-01", "OBO-FAKE-A", "open", "high", "2026-10-20", "2026-10-26"),
            # Closed after-sales ticket on CRM-FAKE-01 -> with construction excluded, CRM-FAKE-01 is P3!
            self.Ticket("OTO-AS-101", "OBO-FAKE-A", "closed", "low", None, "2026-10-26"),
            # Normal open ticket on CRM-FAKE-02 -> would be P2 without ledger, but EXPIRED window forces 待人工核实!
            self.Ticket("OTO-AS-201", "OBO-FAKE-B", "open", "normal", "2026-10-30", "2026-10-26"),
        ]
        report = build_maintenance_report(
            self.page,
            tickets,
            self.crosswalk,
            self.as_of,
            delivery_ledger=ledger,
        )
        self.assertEqual(len(report.construction_quarantined), 1)
        self.assertEqual(report.construction_quarantined[0]["ticket_id"], "OTO-BUILD-FAKE-01")
        self.assertTrue(any(w["kind"] == "construction_ticket_excluded" for w in report.warnings))

        by_cid = {r["customer_id"]: r for r in report.rows}
        self.assertEqual(by_cid["CRM-FAKE-01"]["priority"], "P3-暂不需跟进")
        self.assertIn("处于维保期内（2026-10-26~2027-10-25）", by_cid["CRM-FAKE-01"]["service_known"])
        self.assertEqual(by_cid["CRM-FAKE-02"]["priority"], "待人工核实")
        self.assertIn("维保期已届满", by_cid["CRM-FAKE-02"]["review_needed"])

        # Conflicting customer on construction ticket fails closed!
        bad_tickets = [
            self.Ticket("OTO-BUILD-FAKE-01", "OBO-FAKE-B", "open", "high", "2026-10-20", "2026-10-26")
        ]
        with self.assertRaisesRegex(MaintenanceContractError, "conflicts with delivery project customer"):
            build_maintenance_report(self.page, bad_tickets, self.crosswalk, self.as_of, delivery_ledger=ledger)

    def test_05_unaccepted_or_future_window_deliveries_force_manual_review(self):
        one_page = CustomerPage(
            items=[CustomerSummary(id="CRM-FAKE-01", name="模拟甲")],
            total=1,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        cw = Crosswalk.from_mapping({"OBO-FAKE-A": "CRM-FAKE-01"}, source=SOURCE_SYNTHETIC_CROSSWALK)
        h = parse_handover_record(self.handover_doc["records"][0])
        closed_ticket = [self.Ticket("T-OK", "OBO-FAKE-A", "closed", "low", None, "2026-10-26")]

        for patch in (
            {"delivery_stage": "in_construction"},
            {"acceptance_ref": None},
            {"created_on": "2026-10-26", "accepted_on": "2026-10-25"},
            {"maintenance_start_on": "2026-11-01", "maintenance_end_on": "2027-10-31"},
            {"maintenance_start_on": "2026-10-26", "maintenance_end_on": "2026-10-20"},
        ):
            with self.subTest(patch=patch):
                d_raw = copy.deepcopy(self.delivery_doc["records"][0])
                d_raw.update(patch)
                d = parse_delivery_record(d_raw)
                ledger = DeliveryLedger.build([h], [d], known_customer_ids={"CRM-FAKE-01"}, as_of=self.as_of)
                report = build_maintenance_report(one_page, closed_ticket, cw, self.as_of, delivery_ledger=ledger)
                self.assertEqual(report.rows[0]["priority"], "待人工核实")
                if patch.get("created_on") == "2026-10-26":
                    ctx = ledger.customer_contexts["CRM-FAKE-01"]
                    self.assertEqual(ctx.window_status, "UNVERIFIED")
                    self.assertTrue(any("验收日期早于立项日期" in i for i in ctx.review_issues))
                    self.assertIn("验收日期早于立项日期", report.rows[0]["review_needed"])

    def test_06_crm_detail_enrichment_in_maintenance_service(self):
        routes = {
            ("POST", "/account/page"): {"list": [{"id": "CRM-1", "name": None}, {"id": "CRM-2", "name": "列表名"}], "total": 2},
            ("GET", "/account/get/CRM-1"): {"id": "CRM-1", "name": "详情补全医院甲"},
            ("GET", "/account/get/CRM-2"): {"id": "CRM-2", "name": "列表名"},
        }
        adapter = CordysCRMAdapter(MockTransport(routes))
        cw = Crosswalk.from_mapping({}, source=SOURCE_SYNTHETIC_CROSSWALK)
        report = build_maintenance_report_from_crm(
            adapter, [], cw, self.as_of, include_customer_details=True
        )
        by_cid = {r["customer_id"]: r for r in report.rows}
        self.assertEqual(by_cid["CRM-1"]["customer_name"], "详情补全医院甲")
        self.assertEqual(by_cid["CRM-2"]["customer_name"], "列表名")

        # Conflicting list name vs detail name fails closed!
        conflict_routes = dict(routes)
        conflict_routes[("GET", "/account/get/CRM-2")] = {"id": "CRM-2", "name": "不一致名称"}
        with self.assertRaisesRegex(MaintenanceContractError, "list name conflicts with detail name"):
            build_maintenance_report_from_crm(
                CordysCRMAdapter(MockTransport(conflict_routes)),
                [],
                cw,
                self.as_of,
                include_customer_details=True,
            )

        # Unverified detail source rejected!
        page = CustomerPage(items=[CustomerSummary(id="CRM-1")], total=1, source=SOURCE_SYNTHETIC_FIXTURE)
        with self.assertRaises(ExecutionModeError):
            build_maintenance_report(
                page,
                [],
                cw,
                self.as_of,
                customer_details={"CRM-1": CustomerDetail(id="CRM-1", name="x", source="unverified")},
            )

    def test_07_readonly_verified_mode_for_handover_and_delivery_ledger(self):
        ro_h_raw = {
            "handover_id": "HO-RO-1",
            "crm_customer_id": "CRM-RO-1",
            "contract_ref": "CTR-RO-1",
            "contract_status": "signed",
            "signed_on": "2026-10-20",
            "from_role": "Sales Agent",
            "to_role": "Project Agent",
            "maintenance_clause_present": True,
        }
        ro_d_raw = {
            "project_id": "PRJ-RO-1",
            "handover_id": "HO-RO-1",
            "crm_customer_id": "CRM-RO-1",
            "delivery_stage": "accepted",
            "acceptance_ref": "ACC-RO-1",
            "accepted_on": "2026-10-22",
            "maintenance_start_on": "2026-10-23",
            "maintenance_end_on": "2027-10-22",
        }
        h = parse_handover_record(ro_h_raw, mode=ExecutionMode.READONLY_VERIFIED)
        d = parse_delivery_record(ro_d_raw, mode=ExecutionMode.READONLY_VERIFIED)
        ledger = DeliveryLedger.build(
            [h], [d], known_customer_ids={"CRM-RO-1"}, as_of=self.as_of, mode=ExecutionMode.READONLY_VERIFIED
        )
        # Mode mismatch between ledger and build_maintenance_report is rejected
        syn_page = CustomerPage(items=[CustomerSummary(id="CRM-RO-1")], total=1, source=SOURCE_SYNTHETIC_FIXTURE)
        with self.assertRaisesRegex(ExecutionModeError, "delivery_ledger mode"):
            build_maintenance_report(
                syn_page,
                [],
                Crosswalk.from_mapping({}, source=SOURCE_SYNTHETIC_CROSSWALK),
                self.as_of,
                delivery_ledger=ledger,
            )

        ro_transport = ReadonlyTransport(
            lambda method, path, **kw: (
                Response(200, {"list": [{"id": "CRM-RO-1", "name": None}], "total": 1})
                if method == "POST"
                else Response(200, {"id": "CRM-RO-1", "name": "只读详情客户"})
            )
        )
        verified_otobo = {f: "VERIFIED_SCHEMA" for f in REQUIRED_OTOBO_FIELDS}
        report = build_maintenance_report_from_crm(
            CordysCRMAdapter(ro_transport),
            [self.Ticket("OTO-RO-1", "OBO-RO-1", "closed", "low", None, "2026-10-26")],
            Crosswalk.from_mapping({"OBO-RO-1": "CRM-RO-1"}, source=SOURCE_READONLY_VERIFIED),
            self.as_of,
            mode=ExecutionMode.READONLY_VERIFIED,
            crm_field_status=CRM_FIELD_STATUS,
            otobo_field_status=verified_otobo,
            cross_system_status="VERIFIED_SCHEMA",
            delivery_ledger=ledger,
            include_customer_details=True,
        )
        self.assertEqual(report.rows[0]["priority"], "P3-暂不需跟进")
        self.assertEqual(report.rows[0]["customer_name"], "只读详情客户")
        self.assertIn("readonly_verified:CRM/CRM-RO-1", report.rows[0]["provenance"])

    def test_08_legacy_grandfathered_handover_and_cutover_date_guard(self):
        legacy_raw = {
            "_fixture_marker": SYNTHETIC_MARKER,
            "handover_id": "HO-LEGACY-01",
            "crm_customer_id": "CRM-FAKE-01",
            "contract_ref": "",
            "contract_status": "unknown",
            "created_on": "2026-10-15",
            "from_role": "Sales Agent",
            "to_role": "Project Agent",
            "legacy_grandfathered": True,
            "legacy_waiver_reason": "FNOS 2026-11-28 切分前已由商机桥立项的技术执行在途项目",
        }
        # Default strict parser rejects legacy_grandfathered records!
        with self.assertRaisesRegex(HandoverContractError, "allow_legacy_missing_contract"):
            parse_handover_record(legacy_raw)

        # Missing waiver reason or missing created_on is rejected even when allow_legacy_missing_contract=True!
        no_reason = copy.deepcopy(legacy_raw)
        no_reason["legacy_waiver_reason"] = "   "
        with self.assertRaisesRegex(HandoverContractError, "legacy_waiver_reason"):
            parse_handover_record(no_reason, allow_legacy_missing_contract=True)

        no_created = copy.deepcopy(legacy_raw)
        no_created.pop("created_on")
        with self.assertRaisesRegex(HandoverContractError, "created_on"):
            parse_handover_record(no_created, allow_legacy_missing_contract=True)

        rec = parse_handover_record(legacy_raw, allow_legacy_missing_contract=True)
        self.assertIsNone(rec.contract_ref)
        self.assertTrue(rec.legacy_grandfathered)

        # Missing legacy_cutover_date MUST block legacy waiver (cannot skip cutover check!)
        no_cutover = assess_handover_for_delivery(
            rec,
            known_customer_ids={"CRM-FAKE-01"},
            as_of=self.as_of,
            legacy_cutover_date=None,
        )
        self.assertFalse(no_cutover.eligible_for_delivery)
        self.assertEqual(no_cutover.status, "MANUAL_REVIEW")
        self.assertTrue(any("legacy_cutover_date" in r for r in no_cutover.reasons))

        # Pre-cutover legacy project is allowed under LEGACY_GRANDFATHERED with explicit audit warning
        ok = assess_handover_for_delivery(
            rec,
            known_customer_ids={"CRM-FAKE-01"},
            as_of=self.as_of,
            legacy_cutover_date=date(2026, 10, 20),
        )
        self.assertTrue(ok.eligible_for_delivery)
        self.assertEqual(ok.status, "LEGACY_GRANDFATHERED")
        self.assertTrue(any("合同编号为空" in w for w in ok.warnings))

        # Post-cutover project cannot abuse legacy_grandfathered!
        post_cutover = assess_handover_for_delivery(
            rec,
            known_customer_ids={"CRM-FAKE-01"},
            as_of=self.as_of,
            legacy_cutover_date=date(2026, 10, 10),
        )
        self.assertFalse(post_cutover.eligible_for_delivery)
        self.assertEqual(post_cutover.status, "MANUAL_REVIEW")
        self.assertTrue(any("晚于历史豁免切分日" in r for r in post_cutover.reasons))

        # Future created_on rejected even if legacy_cutover_date is in the future
        future_raw = copy.deepcopy(legacy_raw)
        future_raw["created_on"] = "2026-10-29"
        future_rec = parse_handover_record(future_raw, allow_legacy_missing_contract=True)
        future_res = assess_handover_for_delivery(
            future_rec,
            known_customer_ids={"CRM-FAKE-01"},
            as_of=self.as_of,
            legacy_cutover_date=date(2026, 11, 1),
        )
        self.assertFalse(future_res.eligible_for_delivery)
        self.assertTrue(any("位于未来" in r for r in future_res.reasons))

        # Unknown CRM customer still blocked even under legacy_grandfathered!
        unknown_cust = assess_handover_for_delivery(
            rec,
            known_customer_ids=set(),
            as_of=self.as_of,
            legacy_cutover_date=date(2026, 10, 20),
        )
        self.assertFalse(unknown_cust.eligible_for_delivery)

    def test_09_legacy_in_flight_delivery_cutover_guard_and_strict_shadow_audit(self):
        from handover_delivery_service import DeliveryRecord, run_shadow_compliance_audit

        legacy_delivery_raw = {
            "_fixture_marker": SYNTHETIC_MARKER,
            "project_id": "PRJ-FNOS-INFLIGHT-01",
            "handover_id": None,
            "crm_customer_id": "CRM-FAKE-01",
            "delivery_stage": "in_construction",
            "construction_ticket_refs": ["OTO-BUILD-INFLIGHT-1"],
            "created_on": "2026-10-15",
            "legacy_grandfathered": True,
            "legacy_waiver_reason": "FNOS 既有技术执行阶段在途项目（合同编号待补录）",
        }
        # Default strict parser rejects legacy in-flight delivery without handover_id
        with self.assertRaisesRegex(DeliveryContractError, "allow_legacy_in_flight"):
            parse_delivery_record(legacy_delivery_raw)

        # Missing created_on on legacy delivery is rejected fail-closed!
        no_created = copy.deepcopy(legacy_delivery_raw)
        no_created.pop("created_on")
        with self.assertRaisesRegex(DeliveryContractError, "created_on"):
            parse_delivery_record(no_created, allow_legacy_in_flight=True)

        legacy_d = parse_delivery_record(legacy_delivery_raw, allow_legacy_in_flight=True)
        known_ids = {c.id for c in self.page.items}

        # DeliveryLedger.build MUST enforce legacy_cutover_date and created_on <= legacy_cutover_date!
        with self.assertRaisesRegex(DeliveryContractError, "legacy_cutover_date"):
            DeliveryLedger.build([], [legacy_d], known_customer_ids=known_ids, as_of=self.as_of)

        with self.assertRaisesRegex(DeliveryContractError, "after legacy_cutover_date"):
            DeliveryLedger.build(
                [],
                [legacy_d],
                known_customer_ids=known_ids,
                as_of=self.as_of,
                legacy_cutover_date=date(2026, 10, 10),
            )

        # Direct DeliveryRecord construction without created_on is also rejected by DeliveryLedger.build
        direct_missing_date = DeliveryRecord(
            project_id="PRJ-DIRECT-NO-DATE",
            handover_id=None,
            crm_customer_id="CRM-FAKE-01",
            delivery_stage="in_construction",
            source=SOURCE_SYNTHETIC_FIXTURE,
            legacy_grandfathered=True,
            legacy_waiver_reason="waiver",
            created_on=None,
        )
        with self.assertRaisesRegex(DeliveryContractError, "created_on"):
            DeliveryLedger.build(
                [],
                [direct_missing_date],
                known_customer_ids=known_ids,
                as_of=self.as_of,
                legacy_cutover_date=date(2026, 10, 20),
            )

        # Valid pre-cutover legacy in-flight project succeeds in DeliveryLedger.build
        ledger = DeliveryLedger.build(
            [],
            [legacy_d],
            known_customer_ids=known_ids,
            as_of=self.as_of,
            legacy_cutover_date=date(2026, 10, 20),
        )
        audit = run_shadow_compliance_audit(ledger, as_of=self.as_of)
        self.assertEqual(audit.legacy_grandfathered_projects, ("PRJ-FNOS-INFLIGHT-01",))
        self.assertEqual(audit.missing_contract_refs, ("PRJ-FNOS-INFLIGHT-01",))
        self.assertTrue(any("PRJ-FNOS-INFLIGHT-01" in v for v in audit.strict_violations))
        self.assertEqual(audit.construction_tickets_quarantined, ("OTO-BUILD-INFLIGHT-1",))
        self.assertFalse(audit.ready_for_strict_enforcement)

        # Still quarantines construction tickets and keeps maintenance window fail-closed (待人工核实)!
        tickets = [
            self.Ticket("OTO-BUILD-INFLIGHT-1", "OBO-FAKE-A", "open", "high", "2026-10-20", "2026-10-26"),
            self.Ticket("OTO-AS-OK-1", "OBO-FAKE-A", "closed", "low", None, "2026-10-26"),
        ]
        report = build_maintenance_report(
            self.page, tickets, self.crosswalk, self.as_of, delivery_ledger=ledger
        )
        self.assertEqual(len(report.construction_quarantined), 1)
        by_cid = {r["customer_id"]: r for r in report.rows}
        self.assertEqual(by_cid["CRM-FAKE-01"]["priority"], "待人工核实")
        self.assertIn("转正式维保前须补录", by_cid["CRM-FAKE-01"]["review_needed"])

    def test_10_formal_maintenance_requires_signed_contract_even_if_legacy_waived(self):
        from handover_delivery_service import run_shadow_compliance_audit

        one_page = CustomerPage(
            items=[CustomerSummary(id="CRM-FAKE-01", name="模拟甲")],
            total=1,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        cw = Crosswalk.from_mapping({"OBO-FAKE-A": "CRM-FAKE-01"}, source=SOURCE_SYNTHETIC_CROSSWALK)
        closed_ticket = [self.Ticket("T-OK", "OBO-FAKE-A", "closed", "low", None, "2026-10-26")]

        for bad_status in ("void", "pending_approval", "unknown"):
            with self.subTest(contract_status=bad_status):
                h_raw = {
                    "_fixture_marker": SYNTHETIC_MARKER,
                    "handover_id": "HO-LEGACY-UNSIGNED",
                    "crm_customer_id": "CRM-FAKE-01",
                    "contract_ref": "CTR-LEGACY-DRAFT-01",
                    "contract_status": bad_status,
                    "created_on": "2026-10-15",
                    "from_role": "Sales Agent",
                    "to_role": "Project Agent",
                    "maintenance_clause_present": True,
                    "legacy_grandfathered": True,
                    "legacy_waiver_reason": "历史在途项目豁免",
                }
                d_raw = {
                    "_fixture_marker": SYNTHETIC_MARKER,
                    "project_id": "PRJ-LEGACY-ACCEPTED",
                    "handover_id": "HO-LEGACY-UNSIGNED",
                    "crm_customer_id": "CRM-FAKE-01",
                    "delivery_stage": "accepted",
                    "created_on": "2026-10-16",
                    "acceptance_ref": "ACC-LEGACY-01",
                    "accepted_on": "2026-10-25",
                    "maintenance_start_on": "2026-10-26",
                    "maintenance_end_on": "2027-10-25",
                }
                h = parse_handover_record(h_raw, allow_legacy_missing_contract=True)
                d = parse_delivery_record(d_raw)
                ledger = DeliveryLedger.build(
                    [h],
                    [d],
                    known_customer_ids={"CRM-FAKE-01"},
                    as_of=self.as_of,
                    legacy_cutover_date=date(2026, 10, 20),
                )
                # Waived for delivery execution, but MUST NOT become ACTIVE formal maintenance!
                self.assertTrue(ledger.handover_assessments["HO-LEGACY-UNSIGNED"].eligible_for_delivery)
                ctx = ledger.customer_contexts["CRM-FAKE-01"]
                self.assertEqual(ctx.window_status, "UNVERIFIED")
                self.assertTrue(any("非 signed" in i for i in ctx.review_issues))

                report = build_maintenance_report(
                    one_page, closed_ticket, cw, self.as_of, delivery_ledger=ledger
                )
                self.assertEqual(report.rows[0]["priority"], "待人工核实")

                audit = run_shadow_compliance_audit(ledger, as_of=self.as_of)
                self.assertFalse(audit.ready_for_strict_enforcement)
                self.assertTrue(any("非 signed" in v for v in audit.strict_violations))
                self.assertEqual(audit.legacy_grandfathered_projects, ("PRJ-LEGACY-ACCEPTED",))

    def test_11_shadow_compliance_audit_enforces_strict_delivery_and_clean_readiness(self):
        from handover_delivery_service import run_shadow_compliance_audit

        handovers = [parse_handover_record(r) for r in self.handover_doc["records"]]
        deliveries = [parse_delivery_record(r) for r in self.delivery_doc["records"]]
        known_ids = {c.id for c in self.page.items}

        clean_ledger = DeliveryLedger.build(
            handovers, deliveries, known_customer_ids=known_ids, as_of=self.as_of
        )
        clean_audit = run_shadow_compliance_audit(clean_ledger, as_of=self.as_of)
        self.assertEqual(clean_audit.strict_violations, ())
        self.assertEqual(clean_audit.legacy_grandfathered_projects, ())
        self.assertEqual(clean_audit.missing_contract_refs, ())
        self.assertTrue(clean_audit.ready_for_strict_enforcement)

        # Delivery-level strict violations MUST be caught by shadow audit (never ready_for_strict_enforcement!)
        for label, patch, expected_substr in (
            ("unknown_stage", {"delivery_stage": "unknown_stage"}, "未知"),
            ("missing_acceptance_ref", {"acceptance_ref": None}, "缺失验收单编号"),
            ("inverted_maintenance", {"maintenance_start_on": "2026-10-26", "maintenance_end_on": "2026-10-20"}, "维保有效期"),
            ("future_accepted_on", {"accepted_on": "2026-10-29"}, "验收日期"),
            (
                "unaccepted_with_past_accepted_on",
                {"delivery_stage": "in_construction", "accepted_on": "2026-10-25"},
                "未验收阶段",
            ),
            (
                "unaccepted_with_invalid_accepted_on",
                {"delivery_stage": "pending_acceptance", "accepted_on": "not-a-date"},
                "验收日期无效或晚于基准日",
            ),
            (
                "unaccepted_with_future_accepted_on",
                {"delivery_stage": "planned", "accepted_on": "2026-10-29"},
                "验收日期无效或晚于基准日",
            ),
            (
                "unaccepted_with_inverted_maintenance",
                {
                    "delivery_stage": "in_construction",
                    "accepted_on": None,
                    "maintenance_start_on": "2026-10-26",
                    "maintenance_end_on": "2026-10-20",
                },
                "维保有效期",
            ),
            (
                "accepted_before_created_on",
                {"created_on": "2026-10-26", "accepted_on": "2026-10-25"},
                "验收日期早于立项日期",
            ),
        ):
            with self.subTest(case=label):
                bad_d_raw = copy.deepcopy(self.delivery_doc["records"][0])
                bad_d_raw.update(patch)
                bad_d = parse_delivery_record(bad_d_raw)
                bad_ledger = DeliveryLedger.build(
                    [handovers[0]], [bad_d], known_customer_ids=known_ids, as_of=self.as_of
                )
                bad_audit = run_shadow_compliance_audit(bad_ledger, as_of=self.as_of)
                self.assertFalse(bad_audit.ready_for_strict_enforcement)
                self.assertTrue(
                    any(expected_substr in v for v in bad_audit.strict_violations),
                    f"expected {expected_substr!r} in {bad_audit.strict_violations!r}",
                )

        # Standalone legacy handover (without delivery yet) must still trigger strict violations in shadow audit!
        standalone_legacy_h = parse_handover_record(
            {
                "_fixture_marker": SYNTHETIC_MARKER,
                "handover_id": "HO-LEG-STANDALONE",
                "crm_customer_id": "CRM-FAKE-01",
                "contract_ref": "CTR-DRAFT-ONLY",
                "contract_status": "pending_approval",
                "created_on": "2026-10-15",
                "from_role": "Sales Agent",
                "to_role": "Project Agent",
                "legacy_grandfathered": True,
                "legacy_waiver_reason": "历史豁免在途",
            },
            allow_legacy_missing_contract=True,
        )
        standalone_ledger = DeliveryLedger.build(
            [standalone_legacy_h],
            [],
            known_customer_ids=known_ids,
            as_of=self.as_of,
            legacy_cutover_date=date(2026, 10, 20),
        )
        standalone_audit = run_shadow_compliance_audit(standalone_ledger, as_of=self.as_of)
        self.assertFalse(standalone_audit.ready_for_strict_enforcement)
        self.assertTrue(any("非 signed" in v for v in standalone_audit.strict_violations))

        # Delivery reusing a pre-cutover legacy handover MUST provide valid created_on <= legacy_cutover_date
        legacy_h = parse_handover_record(
            {
                "_fixture_marker": SYNTHETIC_MARKER,
                "handover_id": "HO-LEG-REUSE",
                "crm_customer_id": "CRM-FAKE-01",
                "contract_ref": "",
                "contract_status": "unknown",
                "created_on": "2026-10-15",
                "from_role": "Sales Agent",
                "to_role": "Project Agent",
                "legacy_grandfathered": True,
                "legacy_waiver_reason": "历史豁免",
            },
            allow_legacy_missing_contract=True,
        )
        missing_date_reuse_d = parse_delivery_record(
            {
                "_fixture_marker": SYNTHETIC_MARKER,
                "project_id": "PRJ-REUSE-NO-DATE",
                "handover_id": "HO-LEG-REUSE",
                "crm_customer_id": "CRM-FAKE-01",
                "delivery_stage": "in_construction",
            }
        )
        with self.assertRaisesRegex(DeliveryContractError, "requires valid created_on date"):
            DeliveryLedger.build(
                [legacy_h],
                [missing_date_reuse_d],
                known_customer_ids=known_ids,
                as_of=self.as_of,
                legacy_cutover_date=date(2026, 10, 20),
            )

        pre_cutover_reuse_d = parse_delivery_record(
            {
                "_fixture_marker": SYNTHETIC_MARKER,
                "project_id": "PRJ-REUSE-NO-CUTOVER",
                "handover_id": "HO-LEG-REUSE",
                "crm_customer_id": "CRM-FAKE-01",
                "delivery_stage": "in_construction",
                "created_on": "2026-10-16",
            }
        )
        with self.assertRaisesRegex(DeliveryContractError, "requires explicit legacy_cutover_date"):
            DeliveryLedger.build(
                [legacy_h],
                [pre_cutover_reuse_d],
                known_customer_ids=known_ids,
                as_of=self.as_of,
                legacy_cutover_date=None,
            )

        post_cutover_d = parse_delivery_record(
            {
                "_fixture_marker": SYNTHETIC_MARKER,
                "project_id": "PRJ-POST-CUTOVER",
                "handover_id": "HO-LEG-REUSE",
                "crm_customer_id": "CRM-FAKE-01",
                "delivery_stage": "in_construction",
                "created_on": "2026-10-25",
            }
        )
        with self.assertRaisesRegex(DeliveryContractError, "cannot reuse legacy handover"):
            DeliveryLedger.build(
                [legacy_h],
                [post_cutover_d],
                known_customer_ids=known_ids,
                as_of=self.as_of,
                legacy_cutover_date=date(2026, 10, 20),
            )


if __name__ == "__main__":
    unittest.main()
