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

from adapters import (
    C_TICKET_001_FIELD_PAIRS,
    CRM_FIELD_STATUS,
    OTOBO_FIELD_STATUS,
    REQUIRED_CRM_FIELDS,
    REQUIRED_OTOBO_FIELDS,
    SOURCE_READONLY_TRANSPORT,
    TRANSIENT_HTTP_STATUSES,
    ContractDriftError,
    CordysCRMAdapter,
    IncompleteCustomerListError,
    MockTransport,
    OfflineNetworkDisabled,
    OfflineTransport,
    ReadonlyTransport,
    ReadonlyViolationError,
    Response,
    TransientUpstreamError,
    TransportError,
    UnverifiedFieldError,
    is_readonly_transport,
    require_verified,
    require_verified_for_readonly,
)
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


class ReadonlyTransportSubclass(ReadonlyTransport):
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

    def test_42_finding_4_http_429_502_503_raise_transient_upstream_distinct_from_drift(self):
        """第 8 节发现 4 修复：429/502/503 拆分为 TransientUpstreamError，401/403/404/500 仍为 ContractDriftError。"""
        self.assertEqual(TRANSIENT_HTTP_STATUSES, frozenset({429, 502, 503}))
        self.assertTrue(issubclass(TransientUpstreamError, TransportError))
        self.assertFalse(issubclass(TransientUpstreamError, ContractDriftError))
        for status in (429, 502, 503):
            with self.subTest(transient_status=status):
                mt = MockTransport({("POST", "/account/page"): Response(status, {"error": "unavailable"})})
                with self.assertRaisesRegex(TransientUpstreamError, f"CRM list transient HTTP status {status}") as ctx:
                    CordysCRMAdapter(mt).list_customers()
                self.assertEqual(ctx.exception.status, status)
                self.assertNotIsInstance(ctx.exception, ContractDriftError)
        for status in (401, 403, 404, 500, 504):
            with self.subTest(drift_status=status):
                mt = MockTransport({("POST", "/account/page"): Response(status, {"error": "drift"})})
                with self.assertRaisesRegex(ContractDriftError, f"CRM list HTTP status {status}"):
                    CordysCRMAdapter(mt).list_customers()

    def test_43_transient_upstream_error_on_later_page_fails_closed(self):
        for status in (429, 502, 503):
            with self.subTest(status=status):
                pages = [Response(200, {"list": rows("A"), "total": 2}), Response(status, {})]
                mt = MockTransport({("POST", "/account/page"): lambda body, p=pages: p[body["current"] - 1]})
                with self.assertRaises(TransientUpstreamError) as ctx:
                    CordysCRMAdapter(mt).list_all_customers(page_size=1)
                self.assertEqual(ctx.exception.status, status)
        with self.assertRaises(TypeError):
            TransientUpstreamError(True)  # bool is not accepted as HTTP status int

    def test_44_finding_5_whitespace_customer_name_normalized_to_none(self):
        adapter = CordysCRMAdapter()
        for blank in ("", "   ", "\t\n "):
            with self.subTest(blank=blank):
                page = adapter.normalize_list_response({"list": [{"id": "CRM-1", "name": blank}], "total": 1})
                self.assertIsNone(page.items[0].name)
                detail = adapter.normalize_detail_response({"id": "CRM-1", "name": blank})
                self.assertIsNone(detail.name)
        for invalid in (123, ["name"]):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ContractDriftError):
                    adapter.normalize_list_response({"list": [{"id": "CRM-1", "name": invalid}], "total": 1})
                with self.assertRaises(ContractDriftError):
                    adapter.normalize_detail_response({"id": "CRM-1", "name": invalid})

    def test_45_mapping_unifies_ticket_id_and_readonly_verification_gate(self):
        self.assertIn("ticket_id", OTOBO_FIELD_STATUS)
        self.assertNotIn("TicketID", OTOBO_FIELD_STATUS)
        self.assertEqual(REQUIRED_OTOBO_FIELDS, tuple(attr for _, attr in C_TICKET_001_FIELD_PAIRS))
        with self.assertRaisesRegex(UnverifiedFieldError, r"otobo\.ticket_id.*status=UNVERIFIED"):
            require_verified("otobo", "ticket_id")
        with self.assertRaisesRegex(UnverifiedFieldError, r"otobo\.TicketID.*status=None"):
            require_verified("otobo", "TicketID")
        with self.assertRaisesRegex(UnverifiedFieldError, "unknown system"):
            require_verified("unknown", "id")
        with self.assertRaises(UnverifiedFieldError):
            require_verified_for_readonly()

        verified_otobo = {field: "VERIFIED_SCHEMA" for field in REQUIRED_OTOBO_FIELDS}
        with self.assertRaisesRegex(UnverifiedFieldError, r"crosswalk\.customer_link"):
            require_verified_for_readonly(otobo_status=verified_otobo)
        for missing_field in REQUIRED_OTOBO_FIELDS:
            partial_otobo = dict(verified_otobo)
            partial_otobo[missing_field] = "UNVERIFIED"
            with self.assertRaisesRegex(UnverifiedFieldError, f"otobo\\.{missing_field}"):
                require_verified_for_readonly(
                    otobo_status=partial_otobo,
                    cross_system_status="VERIFIED_SCHEMA",
                )
        for missing_crm in REQUIRED_CRM_FIELDS:
            partial_crm = dict(CRM_FIELD_STATUS)
            partial_crm[missing_crm] = "UNVERIFIED"
            with self.assertRaisesRegex(UnverifiedFieldError, f"crm\\.{missing_crm}"):
                require_verified_for_readonly(
                    crm_status=partial_crm,
                    otobo_status=verified_otobo,
                    cross_system_status="VERIFIED_SCHEMA",
                )
        require_verified_for_readonly(
            otobo_status=verified_otobo,
            cross_system_status="VERIFIED_SCHEMA",
        )

    def test_46_readonly_transport_enforces_method_allowlist_and_tags_source(self):
        for forbidden_inner in (OfflineTransport(), MockTransport({}), None, "not-callable"):
            with self.subTest(inner=type(forbidden_inner).__name__):
                with self.assertRaises(TypeError):
                    ReadonlyTransport(forbidden_inner)
        with self.assertRaises(ValueError):
            ReadonlyTransport(lambda *a, **kw: Response(200, {}), allowed_post_paths=("account/page",))

        def fake_sender(method, path, *, json_body=None, headers=None):
            if method == "POST" and path == "/account/page":
                return Response(200, {"list": rows("CRM-RO-1"), "total": 1})
            return Response(200, {"id": "CRM-RO-1", "name": "脱敏客户甲"})

        ro = ReadonlyTransport(fake_sender)
        self.assertTrue(is_readonly_transport(ro))
        page = CordysCRMAdapter(ro).list_all_customers()
        self.assertEqual(page.source, SOURCE_READONLY_TRANSPORT)
        self.assertEqual(ro.calls[0], {
            "method": "POST",
            "path": "/account/page",
            "header_names": sorted(AUTH_HEADER_NAMES),
        })
        self.assertEqual(ro.request("GET", "/account/get/CRM-RO-1").status, 200)

        class DelegateTransport:
            def request(self, method, path, *, json_body=None, headers=None):
                return fake_sender(method, path, json_body=json_body, headers=headers)

        ro_obj = ReadonlyTransport(DelegateTransport())
        self.assertEqual(ro_obj.request("GET", "/account/get/CRM-RO-1", headers={"X-AUTH-TOKEN": "TOP-SECRET-VAL"}).status, 200)
        self.assertNotIn("TOP-SECRET-VAL", repr(ro_obj.calls))

        for bad_method, bad_path, body in (
            ("DELETE", "/account/get/CRM-RO-1", None),
            ("PUT", "/account/get/CRM-RO-1", {"name": "x"}),
            ("PATCH", "/account/get/CRM-RO-1", {"name": "x"}),
            ("POST", "/account/delete", {"id": "CRM-RO-1"}),
            ("GET", "/account/get/CRM-RO-1", {"unexpected": True}),
            ("GET", "relative/path", None),
            (123, "/account/get/CRM-RO-1", None),
        ):
            with self.subTest(method=bad_method, path=bad_path):
                with self.assertRaises(ReadonlyViolationError):
                    ro.request(bad_method, bad_path, json_body=body)  # type: ignore[arg-type]

        for bad_return in ({"raw": "dict"}, Response(True, {})):  # type: ignore[arg-type]
            ro_bad_ret = ReadonlyTransport(lambda *a, r=bad_return, **kw: r)
            with self.assertRaises(TransportError):
                ro_bad_ret.request("GET", "/account/get/CRM-RO-1")

        ro_marked = ReadonlyTransport(
            lambda *a, **kw: Response(200, {"_fixture_marker": SYNTHETIC_MARKER, "list": rows("X"), "total": 1})
        )
        with self.assertRaisesRegex(ContractDriftError, "synthetic-marked"):
            CordysCRMAdapter(ro_marked).list_customers()

        ro_sub = ReadonlyTransportSubclass(fake_sender)
        self.assertFalse(is_readonly_transport(ro_sub))
        self.assertEqual(CordysCRMAdapter(ro_sub).list_customers().source, SOURCE_UNVERIFIED)

    def test_47_get_customer_closed_loop_and_path_hardening(self):
        # Default offline safety lock on get_customer
        with self.assertRaises(OfflineNetworkDisabled):
            CordysCRMAdapter().get_customer("CRM-1")

        # Reject bool pagination args and dot-segment customer IDs
        for bad_bool in (True, False):
            with self.assertRaisesRegex(ContractDriftError, "must be positive"):
                CordysCRMAdapter().list_request(bad_bool, 20)
            with self.assertRaisesRegex(ContractDriftError, "must be positive"):
                CordysCRMAdapter().list_request(1, bad_bool)
        for dot_id in (".", "..", " .. "):
            with self.assertRaisesRegex(ContractDriftError, "dot-segment"):
                CordysCRMAdapter().detail_request(dot_id)

        # Reject protocol-relative '//' paths in ReadonlyTransport
        with self.assertRaises(ValueError):
            ReadonlyTransport(lambda *a, **kw: Response(200, {}), allowed_post_paths=("//evil/page",))
        ro_proto = ReadonlyTransport(lambda *a, **kw: Response(200, {"id": "CRM-1"}))
        with self.assertRaises(ReadonlyViolationError):
            ro_proto.request("GET", "//evil.example/account/get/CRM-1")

        # MockTransport round-trip and mismatched ID rejection
        mt = MockTransport({
            ("GET", "/account/get/CRM-FAKE-01"): Response(200, {"id": "CRM-FAKE-01", "name": "  "}),
            ("GET", "/account/get/CRM-MISMATCH"): Response(200, {"id": "OTHER-ID", "name": "甲"}),
            ("GET", "/account/get/CRM-503"): Response(503, {}),
            ("GET", "/account/get/CRM-404"): Response(404, {}),
        })
        ad = CordysCRMAdapter(mt)
        detail = ad.get_customer("CRM-FAKE-01")
        self.assertEqual(detail.id, "CRM-FAKE-01")
        self.assertIsNone(detail.name)
        self.assertEqual(detail.source, SOURCE_OFFLINE_TRANSPORT)

        with self.assertRaisesRegex(ContractDriftError, "does not match requested"):
            ad.get_customer("CRM-MISMATCH")
        with self.assertRaises(TransientUpstreamError) as ctx:
            ad.get_customer("CRM-503")
        self.assertEqual(ctx.exception.status, 503)
        with self.assertRaisesRegex(ContractDriftError, "404"):
            ad.get_customer("CRM-404")

        # ReadonlyTransport get_customer source & synthetic-marker rejection
        ro = ReadonlyTransport(lambda method, path, **kw: Response(200, {"id": "CRM-RO-9", "name": "脱敏客户"}))
        ro_detail = CordysCRMAdapter(ro).get_customer("CRM-RO-9")
        self.assertEqual((ro_detail.id, ro_detail.name, ro_detail.source), ("CRM-RO-9", "脱敏客户", SOURCE_READONLY_TRANSPORT))

        ro_synth = ReadonlyTransport(
            lambda method, path, **kw: Response(200, {"_fixture_marker": SYNTHETIC_MARKER, "id": "CRM-RO-9"})
        )
        with self.assertRaisesRegex(ContractDriftError, "synthetic-marked"):
            CordysCRMAdapter(ro_synth).get_customer("CRM-RO-9")


if __name__ == "__main__":
    unittest.main()
