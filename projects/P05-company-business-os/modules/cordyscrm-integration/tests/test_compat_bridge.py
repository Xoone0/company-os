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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapters import (ContractDriftError, CordysCRMAdapter, IncompleteCustomerListError,
                      MockTransport, NonSyntheticSourceError, Response,
                      build_report_from_adapter, build_report_from_crm, bridge_mapping,
                      crm_page_to_compat_payload)

COMPAT_SRC = ROOT / "compatibility" / "company_maintenance_offline_compat_v0_1"
ENGINE_PATH = COMPAT_SRC.parent / "company_maintenance_followup_v0" / "followup_v0.py"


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
        cls.mapping = fixture("mapping.json")
        cls.crosswalk = fixture("crosswalk.json")
        cls.otobo = fixture("otobo_ticket_search.json")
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


if __name__ == "__main__":
    unittest.main()
