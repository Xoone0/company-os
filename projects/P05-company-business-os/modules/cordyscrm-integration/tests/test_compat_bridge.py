"""Offline integration tests: recovered CRM adapter -> existing compat layer.

No network, no production API, no modification of the existing compat layer.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapters import (C_TICKET_001_FIELD_PAIRS, ContractDriftError, CordysCRMAdapter,
                      IncompleteCustomerListError, MockTransport, NonSyntheticSourceError,
                      Response, build_report_from_adapter, build_report_from_crm,
                      bridge_mapping, crm_page_to_compat_payload,
                      otobo_tickets_to_compat_payload)

COMPAT_SRC = ROOT / "compatibility" / "company_maintenance_offline_compat_v0_1"
ENGINE_PATH = COMPAT_SRC.parent / "company_maintenance_followup_v0" / "followup_v0.py"
OTOBO_ADAPTER_PATH = (
    ROOT.parents[2] / "P07-after-sales-otobo" / "modules" / "otobo-adapter" / "otobo_adapter.py"
)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def fixture(name: str) -> dict:
    return json.loads((ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8"))


def actual_page(crm_fixture: dict):
    rows = [{"id": x["demo_crm_key"], "name": x.get("demo_crm_label")}
            for x in crm_fixture["items"]]
    return CordysCRMAdapter().normalize_list_response({
        "_fixture_marker": crm_fixture["_fixture_marker"],
        "list": rows, "total": crm_fixture["total"], "current": 1, "pageSize": 6,
    })


class BridgeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compat = load_module("existing_compat", COMPAT_SRC / "compat.py")
        cls.engine = cls.compat.load_original_engine(ENGINE_PATH)
        cls.otobo_mod = load_module("p07_otobo_adapter", OTOBO_ADAPTER_PATH)
        cls.mapping = fixture("mapping.json")
        cls.crosswalk = fixture("crosswalk.json")
        cls.otobo = fixture("otobo_ticket_search.json")
        cls.tickets = cls.otobo_mod.OTOBOAdapter().normalize_search_response(cls.otobo)
        cls.crm = fixture("crm_customer_list.json")
        cls.page = actual_page(cls.crm)

    def report(self, page=None, crosswalk=None, mapping=None):
        return build_report_from_adapter(
            page or self.page, self.otobo, mapping or self.mapping,
            crosswalk or self.crosswalk, self.compat, self.engine, date(2026, 10, 27))

    def test_01_bridge_payload_uses_actual_schema_fields(self):
        payload = crm_page_to_compat_payload(self.page)
        self.assertEqual(payload["_fixture_marker"], "COMPANY_OS_SYNTHETIC_ONLY_V0")
        self.assertEqual(payload["items"][0], {"id": "CRM-FAKE-01", "name": "模拟医院甲"})
        self.assertEqual(payload["total"], 6)

    def test_02_bridge_mapping_uses_id_name_not_demo_fields(self):
        cfg = bridge_mapping(self.mapping)
        self.assertEqual(cfg["crm_fields"], {"customer_id": "id", "customer_name": "name"})
        self.assertEqual(cfg["otobo_fields"], self.mapping["otobo_fields"])
        self.assertEqual(cfg["mapping_evidence"], "SYNTHETIC_TEST_FIELDS_ONLY")

    def test_03_six_customers_consumed_by_maintenance_system(self):
        r = self.report()
        self.assertEqual(len(r.customers), 6)
        self.assertEqual(len(r.rows), 6)
        self.assertEqual(r.customers[0], {"customer_id": "CRM-FAKE-01", "customer_name": "模拟医院甲"})

    def test_04_existing_prioritization_rules_unchanged(self):
        r = self.report()
        first = next(x for x in r.rows if x["customer_id"] == "CRM-FAKE-01")
        self.assertEqual(first["priority"], "P1-优先联系")
        self.assertIn("OTO-FAKE-101", first["ticket_evidence"])

    def test_05_unmatched_ticket_stays_manual(self):
        r = self.report()
        self.assertEqual(len(r.unmatched), 1)
        self.assertEqual(r.unmatched[0]["ticket_id"], "OTO-FAKE-ORPHAN")
        self.assertIn("不可推断", r.unmatched[0]["reason"])

    def test_06_no_crosswalk_forces_manual_review(self):
        cw = copy.deepcopy(self.crosswalk)
        cw["pairs"] = []
        r = self.report(crosswalk=cw)
        self.assertEqual(len(r.unmatched), len(r.tickets))
        self.assertTrue(all(row["priority"] == "待人工核实" for row in r.rows))

    def test_07_missing_name_is_preserved_as_none(self):
        rows = [{"id": "CRM-1"}]
        page = CordysCRMAdapter().normalize_list_response({
            "_fixture_marker": self.crm["_fixture_marker"], "list": rows, "total": 1})
        payload = crm_page_to_compat_payload(page)
        self.assertIsNone(payload["items"][0]["name"])
        cw = copy.deepcopy(self.crosswalk)
        cw["pairs"] = []
        r = self.report(page=page, crosswalk=cw)
        self.assertEqual(r.customers[0]["customer_name"], None)

    def test_08_missing_customer_id_is_rejected_before_bridge(self):
        with self.assertRaises(ContractDriftError):
            CordysCRMAdapter().normalize_list_response({"list": [{"name": "x"}], "total": 1})

    def test_09_duplicate_customer_id_is_rejected_before_bridge(self):
        with self.assertRaises(ContractDriftError):
            CordysCRMAdapter().normalize_list_response({
                "list": [{"id": "A"}, {"id": "A"}], "total": 2})

    def test_10_historical_items_alias_is_rejected_before_bridge(self):
        with self.assertRaises(ContractDriftError):
            CordysCRMAdapter().normalize_list_response({"items": [], "total": 0})

    def test_11_bridge_does_not_create_crosswalk_from_names(self):
        cw = copy.deepcopy(self.crosswalk)
        cw["pairs"] = []
        r = self.report(crosswalk=cw)
        self.assertTrue(all("customer_id" not in str(t.get("reason", "")) for t in r.unmatched))
        self.assertEqual(len(r.unmatched), len(r.tickets))

    def test_12_no_network_is_needed(self):
        # No transport is passed into the bridge; it consumes already-normalized data.
        r = self.report()
        self.assertEqual(len(r.customers), 6)

    def test_13_s9_2_bridge_rejects_non_customer_page(self):
        """第 9 节第 2 条：桥接层拒绝非 CustomerPage 输入。"""
        raw = {"list": [{"id": "CRM-FAKE-01"}], "total": 1}
        with self.assertRaisesRegex(TypeError, "normalized CustomerPage"):
            crm_page_to_compat_payload(raw)

    def test_14_s9_2_bridge_mapping_rejects_unmarked_mapping(self):
        """第 9 节第 2 条：桥接层拒绝没有合成标记或标记不符的映射。"""
        missing = copy.deepcopy(self.mapping)
        missing.pop("_fixture_marker")
        wrong = copy.deepcopy(self.mapping)
        wrong["_fixture_marker"] = "NOT_THE_SYNTHETIC_MARKER"
        for cfg in (missing, wrong):
            with self.subTest(marker=cfg.get("_fixture_marker")):
                with self.assertRaisesRegex(ValueError, "marked synthetic"):
                    bridge_mapping(cfg)

    def crm_rows(self):
        return [{"id": x["demo_crm_key"], "name": x.get("demo_crm_label")} for x in self.crm["items"]]

    def paged_adapter(self, size=2, total=None):
        all_rows = self.crm_rows()
        def respond(body):
            start = (body["current"] - 1) * size
            return {"list": all_rows[start:start + size], "total": len(all_rows) if total is None else total}
        return CordysCRMAdapter(MockTransport({("POST", "/account/page"): respond}))

    def report_from_crm(self, adapter, **kwargs):
        return build_report_from_crm(adapter, self.otobo, self.mapping, self.crosswalk, self.compat,
                                     self.engine, date(2026, 10, 27), **kwargs)

    def test_15_bridge_rejects_unverified_source(self):
        page = CordysCRMAdapter().normalize_list_response({"list": [{"id": "CRM-1"}], "total": 1})
        self.assertEqual(page.source, "unverified")
        with self.assertRaisesRegex(NonSyntheticSourceError, "unverified"):
            crm_page_to_compat_payload(page)
        with self.assertRaisesRegex(NonSyntheticSourceError, "unverified"):
            self.report(page=page)

    def test_16_bridge_rejects_unknown_source_label(self):
        page = replace(self.page, source="production")
        with self.assertRaisesRegex(NonSyntheticSourceError, "production"):
            crm_page_to_compat_payload(page)

    def test_17_bridge_rejects_incomplete_page(self):
        page = replace(self.page, total=100)
        with self.assertRaisesRegex(IncompleteCustomerListError, "6 of 100"):
            crm_page_to_compat_payload(page)
        with self.assertRaisesRegex(IncompleteCustomerListError, "6 of 100"):
            self.report(page=page)

    def test_18_report_from_crm_covers_all_pages(self):
        adapter = self.paged_adapter(size=2)
        r = self.report_from_crm(adapter, page_size=2)
        self.assertEqual(len(adapter.transport.calls), 3)
        self.assertEqual(len(r.customers), 6)
        self.assertEqual(len(r.rows), 6)
        self.assertEqual(r.rows, self.report().rows)

    def test_19_report_from_crm_gives_no_report_when_list_is_incomplete(self):
        with self.assertRaisesRegex(IncompleteCustomerListError, "empty page 4 after 6 of 7"):
            self.report_from_crm(self.paged_adapter(size=2, total=7), page_size=2)

    def test_20_report_from_crm_passes_page_limit(self):
        with self.assertRaisesRegex(IncompleteCustomerListError, "page limit 2"):
            self.report_from_crm(self.paged_adapter(size=2), page_size=2, max_pages=2)

    def test_21_report_from_crm_refuses_non_offline_transport(self):
        class OtherTransport:
            def request(self, method, path, *, json_body=None, headers=None):
                return Response(200, {"_fixture_marker": "COMPANY_OS_SYNTHETIC_ONLY_V0",
                                      "list": [{"id": "CRM-FAKE-01"}], "total": 1})
        with self.assertRaisesRegex(NonSyntheticSourceError, "unverified"):
            self.report_from_crm(CordysCRMAdapter(OtherTransport()))

    def test_22_otobo_tickets_to_compat_payload_translates_c_ticket_001(self):
        for seq in (self.tickets, tuple(self.tickets)):
            payload = otobo_tickets_to_compat_payload(seq, self.mapping)
            self.assertEqual(payload["_fixture_marker"], "COMPANY_OS_SYNTHETIC_ONLY_V0")
            self.assertEqual(payload["demo_ticket_records"], self.otobo["demo_ticket_records"])
            self.assertIsNone(payload["demo_ticket_records"][2]["demo_followup_day"])

    def test_23_build_report_from_crm_and_adapter_accept_normalized_c_ticket_001(self):
        expected = self.report()
        for seq in (self.tickets, tuple(self.tickets)):
            r_adapter = build_report_from_adapter(
                self.page, seq, self.mapping, self.crosswalk,
                self.compat, self.engine, date(2026, 10, 27))
            self.assertEqual(r_adapter, expected)
            r_crm = build_report_from_crm(
                self.paged_adapter(size=2), seq, self.mapping, self.crosswalk,
                self.compat, self.engine, date(2026, 10, 27), page_size=2)
            self.assertEqual(r_crm, expected)

    def test_24_otobo_tickets_to_compat_payload_rejects_unmarked_or_non_dict_mapping(self):
        for bad_cfg in (None, [], {}, {"_fixture_marker": "WRONG"}):
            with self.assertRaisesRegex(ValueError, "marked synthetic"):
                otobo_tickets_to_compat_payload(self.tickets, bad_cfg)
            with self.assertRaisesRegex(ValueError, "marked synthetic"):
                bridge_mapping(bad_cfg)

    def test_25_otobo_tickets_to_compat_payload_rejects_incomplete_otobo_fields(self):
        for bad_fields in (None, [], {}):
            cfg = copy.deepcopy(self.mapping)
            cfg["otobo_fields"] = bad_fields
            with self.assertRaisesRegex(ValueError, "complete otobo_fields"):
                otobo_tickets_to_compat_payload(self.tickets, cfg)
        for cfg_key, _ in C_TICKET_001_FIELD_PAIRS:
            missing_key = copy.deepcopy(self.mapping)
            missing_key["otobo_fields"].pop(cfg_key)
            with self.assertRaisesRegex(ValueError, "complete otobo_fields"):
                otobo_tickets_to_compat_payload(self.tickets, missing_key)
            non_str = copy.deepcopy(self.mapping)
            non_str["otobo_fields"][cfg_key] = 123
            with self.assertRaisesRegex(ValueError, "complete otobo_fields"):
                otobo_tickets_to_compat_payload(self.tickets, non_str)
            blank = copy.deepcopy(self.mapping)
            blank["otobo_fields"][cfg_key] = "   "
            with self.assertRaisesRegex(ValueError, "complete otobo_fields"):
                otobo_tickets_to_compat_payload(self.tickets, blank)

    def test_26_otobo_tickets_to_compat_payload_rejects_non_sequence_and_non_ticket_items(self):
        for bad_tickets in (self.otobo, "not-a-list", 123, None):
            with self.assertRaisesRegex(TypeError, "list or tuple"):
                otobo_tickets_to_compat_payload(bad_tickets, self.mapping)
        with self.assertRaisesRegex(TypeError, "ticket row 0"):
            otobo_tickets_to_compat_payload([{"demo_ticket_key": "OTO-1"}], self.mapping)
        partial = SimpleNamespace(
            ticket_id="OTO-2", customer_ref="OBO-FAKE-A",
            state="fake_work_open", priority="fake_level_normal",
            followup_on="2026-10-28",
        )
        with self.assertRaisesRegex(TypeError, "ticket row 1"):
            otobo_tickets_to_compat_payload([self.tickets[0], partial], self.mapping)

    def test_27_c_ticket_001_non_string_optional_field_rejected_by_compat_layer(self):
        bad_ticket = self.otobo_mod.Ticket(ticket_id="OTO-BAD-1", customer_ref=123)
        with self.assertRaisesRegex(self.compat.OfflineContractError, "string or null"):
            build_report_from_adapter(
                self.page, [bad_ticket], self.mapping, self.crosswalk,
                self.compat, self.engine, date(2026, 10, 27))

    def test_28_finding_5_whitespace_customer_name_normalized_to_missing(self):
        """第 8 节发现 5 修复：纯空白客户名在适配器与桥接层统一判空为 None，在报告中显示 [未提供名称]。"""
        cw = copy.deepcopy(self.crosswalk)
        cw["pairs"] = []
        for blank in ("", "   ", "\t\n"):
            with self.subTest(blank=blank):
                page = CordysCRMAdapter().normalize_list_response({
                    "_fixture_marker": self.crm["_fixture_marker"],
                    "list": [{"id": "CRM-SPACE-1", "name": blank}],
                    "total": 1,
                })
                r = self.report(page=page, crosswalk=cw)
                self.assertIsNone(r.customers[0]["customer_name"])
                self.assertEqual(r.rows[0]["customer_name"], "[未提供名称]")

        from adapters import CustomerPage, CustomerSummary, SOURCE_READONLY_TRANSPORT
        direct_page = CustomerPage(
            items=[CustomerSummary(id="CRM-DIRECT-1", name="   ")],
            total=1,
            source="synthetic_fixture",
        )
        self.assertIsNone(crm_page_to_compat_payload(direct_page)["items"][0]["name"])
        bad_name_page = CustomerPage(
            items=[CustomerSummary(id="CRM-DIRECT-2", name=123)],  # type: ignore[arg-type]
            total=1,
            source="synthetic_fixture",
        )
        with self.assertRaises(TypeError):
            crm_page_to_compat_payload(bad_name_page)

        ro_page = replace(self.page, source=SOURCE_READONLY_TRANSPORT)
        with self.assertRaisesRegex(NonSyntheticSourceError, SOURCE_READONLY_TRANSPORT):
            crm_page_to_compat_payload(ro_page)


if __name__ == "__main__":
    unittest.main()
