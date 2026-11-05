"""Offline tests for the recovered minimal adapters.

No network: MockTransport/OfflineTransport only; synthetic fixtures only.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import (ContractDriftError, CordysCRMAdapter, MockTransport, OfflineNetworkDisabled, OfflineTransport, Response, UnverifiedFieldError, require_verified)
from adapters.crm_adapter import AUTH_HEADER_NAMES


def load_fixture(name: str) -> dict:
    return json.loads((ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8"))


def page_payload() -> dict:
    crm = load_fixture("crm_customer_list.json")
    # The historical fixture uses invented demo_* labels. Map them into a
    # synthetic payload shaped like the recovered schema (list/id/name).
    rows = [{"id": x["demo_crm_key"], "name": x.get("demo_crm_label")}
            for x in crm["items"]]
    return {
        "_fixture_marker": crm["_fixture_marker"],
        "list": rows,
        "total": crm["total"],
        "current": 1,
        "pageSize": 6,
    }


class CRMAdapterTests(unittest.TestCase):
    def test_01_list_request_matches_recovered_contract(self):
        req = CordysCRMAdapter().list_request(2, 10, "医院")
        self.assertEqual(req["method"], "POST")
        self.assertEqual(req["path"], "/account/page")
        self.assertEqual(req["json"], {"current": 2, "pageSize": 10, "keyword": "医院"})
        self.assertEqual(req["header_names"], list(AUTH_HEADER_NAMES))

    def test_02_detail_request_encodes_path_id(self):
        req = CordysCRMAdapter().detail_request("A/B C")
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["path"], "/account/get/A%2FB%20C")
        self.assertIsNone(req["json"])

    def test_03_detail_request_rejects_empty_id(self):
        with self.assertRaises(ContractDriftError):
            CordysCRMAdapter().detail_request("  ")

    def test_04_normalize_actual_list_schema(self):
        page = CordysCRMAdapter().normalize_list_response(page_payload())
        self.assertEqual(page.total, 6)
        self.assertEqual(page.current, 1)
        self.assertEqual(page.page_size, 6)
        self.assertEqual(page.items[0].id, "CRM-FAKE-01")
        self.assertEqual(page.items[0].name, "模拟医院甲")

    def test_05_historical_items_alias_is_rejected(self):
        payload = page_payload()
        payload["items"] = payload.pop("list")
        with self.assertRaisesRegex(ContractDriftError, "items"):
            CordysCRMAdapter().normalize_list_response(payload)

    def test_06_missing_id_is_rejected(self):
        payload = page_payload()
        payload["list"][0].pop("id")
        with self.assertRaisesRegex(ContractDriftError, "id"):
            CordysCRMAdapter().normalize_list_response(payload)

    def test_07_duplicate_id_is_rejected(self):
        payload = page_payload()
        payload["list"][1]["id"] = payload["list"][0]["id"]
        with self.assertRaisesRegex(ContractDriftError, "duplicate"):
            CordysCRMAdapter().normalize_list_response(payload)

    def test_08_total_below_list_length_is_rejected(self):
        payload = page_payload()
        payload["total"] = 1
        with self.assertRaises(ContractDriftError):
            CordysCRMAdapter().normalize_list_response(payload)

    def test_09_name_is_optional_not_defaulted(self):
        payload = page_payload()
        payload["list"][0].pop("name")
        row = CordysCRMAdapter().normalize_list_response(payload).items[0]
        self.assertIsNone(row.name)

    def test_10_detail_schema_id_required_name_optional(self):
        ad = CordysCRMAdapter()
        d = ad.normalize_detail_response({"id": "CRM-1", "name": "客户"})
        self.assertEqual((d.id, d.name), ("CRM-1", "客户"))
        self.assertIsNone(ad.normalize_detail_response({"id": "CRM-1"}).name)
        with self.assertRaises(ContractDriftError):
            ad.normalize_detail_response({"name": "no id"})

    def test_11_mock_transport_round_trip(self):
        mt = MockTransport({("POST", "/account/page"): Response(200, page_payload())})
        page = CordysCRMAdapter(mt).list_customers(1, 6)
        self.assertEqual(page.items[0].id, "CRM-FAKE-01")
        self.assertEqual(mt.calls[0]["path"], "/account/page")
        self.assertEqual(mt.calls[0]["header_names"], sorted(AUTH_HEADER_NAMES))

    def test_12_offline_default_refuses_network(self):
        with self.assertRaises(OfflineNetworkDisabled):
            CordysCRMAdapter().list_customers(1, 6)
        self.assertIsInstance(CordysCRMAdapter().transport, OfflineTransport)

    def test_13_http_error_fails_closed(self):
        mt = MockTransport({("POST", "/account/page"): Response(500, {"error": "x"})})
        with self.assertRaisesRegex(ContractDriftError, "500"):
            CordysCRMAdapter(mt).list_customers()


    def test_22_unverified_fields_cannot_be_promoted(self):
        with self.assertRaises(UnverifiedFieldError):
            require_verified("otobo", "customer_ref")
        require_verified("crm", "id")

    def test_23_s9_1_list_request_rejects_current_below_one(self):
        """第 9 节第 1 条：current 小于 1 时拒绝，等于 1 时接受。"""
        for current in (0, -1):
            with self.subTest(current=current):
                with self.assertRaisesRegex(ContractDriftError, "must be positive"):
                    CordysCRMAdapter().list_request(current, 20)
        self.assertEqual(CordysCRMAdapter().list_request(1, 20)["json"]["current"], 1)

    def test_24_s9_1_list_request_rejects_page_size_below_one(self):
        """第 9 节第 1 条：pageSize 小于 1 时拒绝，等于 1 时接受。"""
        for page_size in (0, -1):
            with self.subTest(page_size=page_size):
                with self.assertRaisesRegex(ContractDriftError, "must be positive"):
                    CordysCRMAdapter().list_request(1, page_size)
        self.assertEqual(CordysCRMAdapter().list_request(1, 1)["json"]["pageSize"], 1)
