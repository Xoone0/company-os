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

from adapters import (ContractDriftError, CordysCRMAdapter, IncompleteCustomerListError, MockTransport, OfflineNetworkDisabled, OfflineTransport, Response, UnverifiedFieldError, require_verified)
from adapters.crm_adapter import (AUTH_HEADER_NAMES, SOURCE_OFFLINE_TRANSPORT, SOURCE_SYNTHETIC_FIXTURE,
                                  SOURCE_UNVERIFIED, SYNTHETIC_MARKER)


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


def paged_transport(pages: list[dict]) -> MockTransport:
    """Serve synthetic list responses by requested page; unknown pages come back empty."""
    def respond(body):
        index = body["current"] - 1
        return pages[index] if index < len(pages) else {"list": [], "total": pages[0]["total"]}
    return MockTransport({("POST", "/account/page"): respond})


def rows(*ids: str) -> list[dict]:
    return [{"id": cid, "name": f"模拟客户{cid}"} for cid in ids]


class SelfDeclaredTransport:
    """Stands in for any non-offline transport; it only returns synthetic rows."""
    data_origin = "offline_transport"

    def request(self, method, path, *, json_body=None, headers=None):
        return Response(200, {"_fixture_marker": SYNTHETIC_MARKER, "list": rows("S1"), "total": 1})


class MockTransportSubclass(MockTransport):
    pass


class ListAllCustomersTests(unittest.TestCase):
    def test_25_reads_every_page_in_order(self):
        mt = paged_transport([{"list": rows("A", "B"), "total": 5}, {"list": rows("C", "D"), "total": 5},
                              {"list": rows("E"), "total": 5}])
        page = CordysCRMAdapter(mt).list_all_customers(page_size=2)
        self.assertEqual([c.id for c in page.items], ["A", "B", "C", "D", "E"])
        self.assertEqual(page.total, 5)
        self.assertEqual([c["json"]["current"] for c in mt.calls], [1, 2, 3])
        self.assertEqual({c["json"]["pageSize"] for c in mt.calls}, {2})

    def test_26_stops_when_first_page_is_complete(self):
        mt = paged_transport([{"list": rows("A", "B"), "total": 2}])
        page = CordysCRMAdapter(mt).list_all_customers(page_size=20)
        self.assertEqual(len(page.items), 2)
        self.assertEqual(len(mt.calls), 1)

    def test_27_empty_customer_list_is_complete(self):
        mt = paged_transport([{"list": [], "total": 0}])
        page = CordysCRMAdapter(mt).list_all_customers()
        self.assertEqual((page.items, page.total), ([], 0))
        self.assertEqual(len(mt.calls), 1)

    def test_28_total_change_is_rejected(self):
        mt = paged_transport([{"list": rows("A", "B"), "total": 3}, {"list": rows("C"), "total": 4}])
        with self.assertRaisesRegex(IncompleteCustomerListError, "total changed from 3 to 4 on page 2"):
            CordysCRMAdapter(mt).list_all_customers(page_size=2)

    def test_29_duplicate_id_across_pages_is_rejected(self):
        mt = paged_transport([{"list": rows("A", "B"), "total": 4}, {"list": rows("B", "C"), "total": 4}])
        with self.assertRaisesRegex(IncompleteCustomerListError, "duplicate customer id 'B' on page 2"):
            CordysCRMAdapter(mt).list_all_customers(page_size=2)

    def test_30_server_repeating_first_page_is_rejected(self):
        mt = MockTransport({("POST", "/account/page"): {"list": rows("A", "B"), "total": 4}})
        with self.assertRaisesRegex(IncompleteCustomerListError, "duplicate customer id 'A' on page 2"):
            CordysCRMAdapter(mt).list_all_customers(page_size=2)

    def test_31_empty_page_before_total_is_rejected(self):
        mt = paged_transport([{"list": rows("A", "B"), "total": 3}])
        with self.assertRaisesRegex(IncompleteCustomerListError, "empty page 2 after 2 of 3"):
            CordysCRMAdapter(mt).list_all_customers(page_size=2)

    def test_32_page_limit_is_rejected(self):
        mt = paged_transport([{"list": rows("A"), "total": 3}, {"list": rows("B"), "total": 3},
                              {"list": rows("C"), "total": 3}])
        with self.assertRaisesRegex(IncompleteCustomerListError, "page limit 2 reached after 2 of 3"):
            CordysCRMAdapter(mt).list_all_customers(page_size=1, max_pages=2)
        self.assertEqual(len(mt.calls), 2)

    def test_33_exactly_reaching_page_limit_is_accepted(self):
        mt = paged_transport([{"list": rows("A"), "total": 2}, {"list": rows("B"), "total": 2}])
        page = CordysCRMAdapter(mt).list_all_customers(page_size=1, max_pages=2)
        self.assertEqual(len(page.items), 2)

    def test_34_more_rows_than_total_is_rejected(self):
        mt = paged_transport([{"list": rows("A", "B"), "total": 3}, {"list": rows("C", "D"), "total": 3}])
        with self.assertRaisesRegex(IncompleteCustomerListError, "read 4 customers but total is 3"):
            CordysCRMAdapter(mt).list_all_customers(page_size=2)

    def test_35_page_limit_must_be_positive_integer(self):
        for value in (0, -1, True, "2"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ContractDriftError, "max_pages"):
                    CordysCRMAdapter(paged_transport([{"list": [], "total": 0}])).list_all_customers(max_pages=value)

    def test_36_http_error_on_later_page_gives_no_partial_list(self):
        pages = [Response(200, {"list": rows("A"), "total": 2}), Response(500, {})]
        mt = MockTransport({("POST", "/account/page"): lambda body: pages[body["current"] - 1]})
        with self.assertRaisesRegex(ContractDriftError, "500"):
            CordysCRMAdapter(mt).list_all_customers(page_size=1)

    def test_37_incomplete_list_error_is_contract_drift(self):
        self.assertTrue(issubclass(IncompleteCustomerListError, ContractDriftError))


class CustomerSourceTests(unittest.TestCase):
    def test_38_normalize_marks_fixture_only_with_exact_marker(self):
        adapter = CordysCRMAdapter()
        cases = ((SYNTHETIC_MARKER, SOURCE_SYNTHETIC_FIXTURE), ("OTHER", SOURCE_UNVERIFIED), (None, SOURCE_UNVERIFIED))
        for marker, expected in cases:
            with self.subTest(marker=marker):
                payload = {"list": rows("A"), "total": 1}
                if marker:
                    payload["_fixture_marker"] = marker
                self.assertEqual(adapter.normalize_list_response(payload).source, expected)

    def test_39_mock_transport_is_offline_source(self):
        page = CordysCRMAdapter(paged_transport([{"list": rows("A"), "total": 1}])).list_customers()
        self.assertEqual(page.source, SOURCE_OFFLINE_TRANSPORT)
        page = CordysCRMAdapter(paged_transport([{"list": rows("A"), "total": 1}])).list_all_customers()
        self.assertEqual(page.source, SOURCE_OFFLINE_TRANSPORT)

    def test_40_other_transport_is_unverified_despite_marker(self):
        adapter = CordysCRMAdapter(SelfDeclaredTransport())
        self.assertEqual(adapter.list_customers().source, SOURCE_UNVERIFIED)
        self.assertEqual(adapter.list_all_customers().source, SOURCE_UNVERIFIED)

    def test_41_transport_subclass_is_not_trusted(self):
        mt = MockTransportSubclass({("POST", "/account/page"): {"list": rows("A"), "total": 1}})
        self.assertEqual(CordysCRMAdapter(mt).list_customers().source, SOURCE_UNVERIFIED)

    def test_42_finding_4_http_503_and_429_raise_contract_drift(self):
        """第 8 节发现 4：503/429/401 等非 200 状态当前统一抛 ContractDriftError，未与接口漂移区分。"""
        for status in (401, 429, 503):
            with self.subTest(status=status):
                mt = MockTransport({("POST", "/account/page"): Response(status, {"error": "unavailable"})})
                with self.assertRaisesRegex(ContractDriftError, f"CRM list HTTP status {status}"):
                    CordysCRMAdapter(mt).list_customers()
