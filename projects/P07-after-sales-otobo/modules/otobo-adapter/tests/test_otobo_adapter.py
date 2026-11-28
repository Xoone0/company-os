"""Offline contract/fixture tests for the P07 adapter."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from otobo_adapter import SYNTHETIC_MARKER, ContractUnavailableError, ManualReview, OTOBOAdapter, Ticket

def load_fixture(name: str) -> dict:
    return json.loads((ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8"))


class OTOBOAdapterTests(unittest.TestCase):
    def setUp(self):
        self.ad = OTOBOAdapter()

    def test_14_no_default_search_path(self):
        with self.assertRaises(ContractUnavailableError):
            self.ad.search_request({})
        with self.assertRaises(ContractUnavailableError):
            self.ad.search_request({"status": "UNVERIFIED", "search_path": "/Ticket"})

    def test_15_explicit_partial_search_contract(self):
        req = self.ad.search_request({"status": "PARTIAL", "search_path": "/Ticket"}, {"limit": 5})
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["path"], "/Ticket")
        self.assertEqual(req["params"], {"limit": 5})

    def test_16_no_guessed_get_path(self):
        with self.assertRaises(ContractUnavailableError):
            self.ad.get_request({"status": "PARTIAL"}, "1")
        with self.assertRaises(ContractUnavailableError):
            self.ad.get_request({"status": "PARTIAL", "get_path": "/Ticket"}, "1")

    def test_17_explicit_get_contract_uses_ticket_placeholder(self):
        req = self.ad.get_request({"status": "PARTIAL", "get_path": "/Ticket/{ticket_id}"}, "T-1")
        self.assertEqual(req["path"], "/Ticket/T-1")

    def test_18_synthetic_search_response_normalized(self):
        tickets = self.ad.normalize_search_response(load_fixture("otobo_ticket_search.json"))
        self.assertEqual(len(tickets), 8)
        self.assertEqual(tickets[0].ticket_id, "OTO-FAKE-101")
        self.assertEqual(tickets[0].customer_ref, "OBO-FAKE-A")
        self.assertIsNone(tickets[2].followup_on)

    def test_19_real_unmarked_otobo_payload_is_rejected(self):
        with self.assertRaises(ContractUnavailableError):
            self.ad.normalize_search_response({"list": []})

    def test_20_missing_customer_link_goes_to_manual_review(self):
        ticket = self.ad.normalize_search_response(load_fixture("otobo_ticket_search.json"))[-1]
        result = self.ad.link_customer(ticket, {"OBO-FAKE-A": "CRM-FAKE-01"})
        self.assertIsInstance(result, ManualReview)
        self.assertEqual(result.ticket_id, "OTO-FAKE-ORPHAN")

    def test_21_explicit_crosswalk_links_customer(self):
        ticket = self.ad.normalize_search_response(load_fixture("otobo_ticket_search.json"))[0]
        result = self.ad.link_customer(ticket, {"OBO-FAKE-A": "CRM-FAKE-01"})
        self.assertEqual(result, "CRM-FAKE-01")

    def test_22_search_request_rejects_non_dict_and_invalid_search_path(self):
        for bad_contract in (None, [], "contract"):
            with self.subTest(contract=bad_contract):
                with self.assertRaisesRegex(ContractUnavailableError, "explicit OTOBO contract is required"):
                    self.ad.search_request(bad_contract)
        for bad_path in (None, 123, "", "Ticket"):
            with self.subTest(search_path=bad_path):
                with self.assertRaisesRegex(ContractUnavailableError, "search_path is unavailable"):
                    self.ad.search_request({"status": "PARTIAL", "search_path": bad_path})
        req = self.ad.search_request({"status": "VERIFIED", "search_path": "/TicketSearch"})
        self.assertEqual(req, {"method": "GET", "path": "/TicketSearch", "params": {}})

    def test_23_get_request_rejects_non_dict_and_unverified_status(self):
        for bad_contract in (None, [], "contract"):
            with self.subTest(contract=bad_contract):
                with self.assertRaisesRegex(ContractUnavailableError, "explicit OTOBO contract is required"):
                    self.ad.get_request(bad_contract, "T-1")
        for bad_status in (None, "UNVERIFIED", "DRAFT"):
            with self.subTest(status=bad_status):
                with self.assertRaisesRegex(ContractUnavailableError, "get contract status is not PARTIAL/VERIFIED"):
                    self.ad.get_request({"status": bad_status, "get_path": "/Ticket/{ticket_id}"}, "T-1")
        for bad_path in (123, ["{ticket_id}"]):
            with self.subTest(get_path=bad_path):
                with self.assertRaisesRegex(ContractUnavailableError, "get_path is unavailable/unknown"):
                    self.ad.get_request({"status": "PARTIAL", "get_path": bad_path}, "T-1")

    def test_24_get_request_rejects_empty_ticket_id_and_strips_whitespace(self):
        contract = {"status": "VERIFIED", "get_path": "/Ticket/{ticket_id}"}
        for bad_id in (None, 123, "", "   "):
            with self.subTest(ticket_id=bad_id):
                with self.assertRaisesRegex(ContractUnavailableError, "ticket_id must be non-empty"):
                    self.ad.get_request(contract, bad_id)
        req = self.ad.get_request(contract, "  T-99  ")
        self.assertEqual(req, {"method": "GET", "path": "/Ticket/T-99", "params": {}})

    def test_25_normalize_rejects_non_dict_payload_and_wrong_marker(self):
        for bad_payload in (None, [], "payload", {"_fixture_marker": "WRONG_MARKER", "demo_ticket_records": []}):
            with self.subTest(payload=bad_payload):
                with self.assertRaisesRegex(ContractUnavailableError, "only marked synthetic fixtures are accepted"):
                    self.ad.normalize_search_response(bad_payload)

    def test_26_normalize_rejects_missing_or_non_list_records(self):
        for bad_records in (None, {}, "not-a-list", 123):
            with self.subTest(records=bad_records):
                payload = {"_fixture_marker": SYNTHETIC_MARKER}
                if bad_records is not None:
                    payload["demo_ticket_records"] = bad_records
                with self.assertRaisesRegex(ContractUnavailableError, "requires demo_ticket_records"):
                    self.ad.normalize_search_response(payload)

    def test_27_normalize_rejects_non_object_row(self):
        payload = {"_fixture_marker": SYNTHETIC_MARKER, "demo_ticket_records": ["not-an-object"]}
        with self.assertRaisesRegex(ContractUnavailableError, "ticket row 0 must be an object"):
            self.ad.normalize_search_response(payload)

    def test_28_normalize_rejects_missing_or_blank_ticket_key_and_strips_tid(self):
        for bad_tid in (None, 123, "", "   "):
            with self.subTest(tid=bad_tid):
                payload = {"_fixture_marker": SYNTHETIC_MARKER, "demo_ticket_records": [{"demo_ticket_key": bad_tid}]}
                with self.assertRaisesRegex(ContractUnavailableError, "ticket row 0 requires demo_ticket_key"):
                    self.ad.normalize_search_response(payload)
        tickets = self.ad.normalize_search_response({
            "_fixture_marker": SYNTHETIC_MARKER,
            "demo_ticket_records": [{"demo_ticket_key": "  OTO-FAKE-999  "}],
        })
        self.assertEqual(tickets[0].ticket_id, "OTO-FAKE-999")

    def test_29_link_customer_handles_missing_ref_or_none_crosswalk(self):
        for ref in (None, ""):
            with self.subTest(customer_ref=ref):
                t = Ticket(ticket_id="OTO-1", customer_ref=ref)
                res = self.ad.link_customer(t, {None: "CRM-1", "": "CRM-1", "OBO-A": "CRM-1"})
                self.assertEqual(res, ManualReview(
                    reason="OTOBO customer_ref has no explicit crosswalk to CRM customer ID",
                    ticket_id="OTO-1", customer_ref=ref))
        t_valid = Ticket(ticket_id="OTO-2", customer_ref="OBO-A")
        for cw in (None, {}):
            with self.subTest(crosswalk=cw):
                res = self.ad.link_customer(t_valid, cw)
                self.assertIsInstance(res, ManualReview)
                self.assertEqual(res.customer_ref, "OBO-A")

    def test_30_c_ticket_001_optional_fields_passthrough_characterization(self):
        """候选 C-TICKET-001 第 3 节第 3 项特征锁：适配器当前原样保留非字符串或空串可选字段，交由 P05 兼容层拒收/归一化。"""
        payload = {
            "_fixture_marker": SYNTHETIC_MARKER,
            "demo_ticket_records": [{
                "demo_ticket_key": "OTO-CHAR-1",
                "demo_otobo_customer_key": 123,
                "demo_ticket_state": "",
                "demo_ticket_priority": None,
                "demo_followup_day": "",
                "demo_record_update_day": "2026-10-26",
            }],
        }
        tickets = self.ad.normalize_search_response(payload)
        self.assertEqual(tickets[0].customer_ref, 123)
        self.assertEqual(tickets[0].state, "")
        self.assertIsNone(tickets[0].priority)
        self.assertEqual(tickets[0].followup_on, "")

    def test_31_get_request_requires_leading_slash_and_url_encodes_ticket_id(self):
        """候选 C-TICKET-001 第 3 节第 5 项收敛：get_request 强制前导 '/' 且对 ticket_id 做 URL 百分号编码。"""
        for bad_path in ("", "Ticket/{ticket_id}", "{ticket_id}", "relative/Ticket/{ticket_id}"):
            with self.subTest(get_path=bad_path):
                with self.assertRaisesRegex(ContractUnavailableError, "get_path is unavailable/unknown"):
                    self.ad.get_request({"status": "PARTIAL", "get_path": bad_path}, "T-1")
        req_encoded = self.ad.get_request({"status": "PARTIAL", "get_path": "/Ticket/{ticket_id}"}, "  A/B C?x=1#f  ")
        self.assertEqual(req_encoded, {"method": "GET", "path": "/Ticket/A%2FB%20C%3Fx%3D1%23f", "params": {}})
        req_traversal = self.ad.get_request({"status": "VERIFIED", "get_path": "/Ticket/{ticket_id}"}, "../admin")
        self.assertEqual(req_traversal, {"method": "GET", "path": "/Ticket/..%2Fadmin", "params": {}})

    def test_32_controlled_iso_timestamp_normalization_switch(self):
        from datetime import timedelta, timezone

        payload = {
            "_fixture_marker": SYNTHETIC_MARKER,
            "demo_ticket_records": [
                {
                    "demo_ticket_key": "OTO-TS-1",
                    "demo_otobo_customer_key": "OBO-FAKE-A",
                    "demo_ticket_state": "fake_work_open",
                    "demo_ticket_priority": "fake_level_normal",
                    "demo_followup_day": "2026-10-28 09:30:00",
                    "demo_record_update_day": "2026-10-26T20:00:00Z",
                },
                {
                    "demo_ticket_key": "OTO-TS-BAD",
                    "demo_followup_day": "tomorrow",
                    "demo_record_update_day": "20261026",
                },
            ],
        }
        # Default False keeps raw values unchanged.
        raw_tickets = self.ad.normalize_search_response(payload)
        self.assertEqual(raw_tickets[0].followup_on, "2026-10-28 09:30:00")
        self.assertEqual(raw_tickets[0].updated_at, "2026-10-26T20:00:00Z")

        # Explicit True without target_tz normalizes valid ISO timestamps to literal YYYY-MM-DD.
        norm_tickets = self.ad.normalize_search_response(payload, normalize_iso_timestamps=True)
        self.assertEqual(norm_tickets[0].followup_on, "2026-10-28")
        self.assertEqual(norm_tickets[0].updated_at, "2026-10-26")
        self.assertEqual(norm_tickets[1].followup_on, "tomorrow")
        self.assertEqual(norm_tickets[1].updated_at, "20261026")

        # Explicit target_tz converts offset-aware timestamps and leaves naive ones unnormalized.
        tz_plus8 = timezone(timedelta(hours=8))
        tz_tickets = self.ad.normalize_search_response(
            payload, normalize_iso_timestamps=True, timestamp_tz=tz_plus8
        )
        self.assertEqual(tz_tickets[0].followup_on, "2026-10-28 09:30:00")
        self.assertEqual(tz_tickets[0].updated_at, "2026-10-27")

        from otobo_adapter import normalize_iso_timestamp_to_date
        for unchanged in ("2026-02-30", "2026-02-30T12:00:00Z", None, "", 123):
            self.assertEqual(
                normalize_iso_timestamp_to_date(unchanged, normalize_iso_timestamps=True),
                unchanged,
            )
        self.assertEqual(
            normalize_iso_timestamp_to_date("2026-10-26T12:00:00.123456789Z", normalize_iso_timestamps=True),
            "2026-10-26",
        )

    def test_33_normalize_get_response_and_upstream_error_envelope_rejection(self):
        detail_payload = {
            "_fixture_marker": SYNTHETIC_MARKER,
            "demo_ticket_record": {
                "demo_ticket_key": "  OTO-DETAIL-1  ",
                "demo_otobo_customer_key": "OBO-FAKE-A",
                "demo_ticket_state": "fake_work_open",
                "demo_ticket_priority": "fake_level_urgent",
                "demo_followup_day": "2026-10-28T09:00:00Z",
                "demo_record_update_day": "2026-10-26T08:00:00Z",
            },
        }
        t = self.ad.normalize_get_response(detail_payload, normalize_iso_timestamps=True)
        self.assertEqual(t.ticket_id, "OTO-DETAIL-1")
        self.assertEqual(t.followup_on, "2026-10-28")
        self.assertEqual(t.updated_at, "2026-10-26")

        with self.assertRaisesRegex(ContractUnavailableError, "demo_ticket_record"):
            self.ad.normalize_get_response({"_fixture_marker": SYNTHETIC_MARKER})

        for err_env in (
            {"_fixture_marker": SYNTHETIC_MARKER, "error": "timeout", "demo_ticket_records": []},
            {"_fixture_marker": SYNTHETIC_MARKER, "status": "failed", "demo_ticket_records": []},
            {"_fixture_marker": SYNTHETIC_MARKER, "status": "ERROR", "demo_ticket_record": {"demo_ticket_key": "T1"}},
        ):
            with self.subTest(envelope=err_env):
                with self.assertRaisesRegex(ContractUnavailableError, "error envelope"):
                    if "demo_ticket_record" in err_env:
                        self.ad.normalize_get_response(err_env)
                    else:
                        self.ad.normalize_search_response(err_env)

    def test_34_dot_segment_protocol_relative_path_and_link_customer_hardening(self):
        with self.assertRaisesRegex(ContractUnavailableError, "search_path is unavailable"):
            self.ad.search_request({"status": "PARTIAL", "search_path": "//evil.example/Ticket"})
        with self.assertRaisesRegex(ContractUnavailableError, "get_path is unavailable/unknown"):
            self.ad.get_request({"status": "PARTIAL", "get_path": "//evil.example/Ticket/{ticket_id}"}, "T-1")
        for dot_tid in (".", "..", " .. "):
            with self.assertRaisesRegex(ContractUnavailableError, "dot-segment"):
                self.ad.get_request({"status": "PARTIAL", "get_path": "/Ticket/{ticket_id}"}, dot_tid)

        # Unhashable or non-string customer_ref and blank target CRM IDs safely route to ManualReview.
        for bad_ref in (["unhashable"], {"k": "v"}, 123, "   "):
            res = self.ad.link_customer(Ticket(ticket_id="OTO-SAFE", customer_ref=bad_ref), {"OBO-A": "CRM-1"})  # type: ignore[arg-type]
            self.assertIsInstance(res, ManualReview)
        blank_target = self.ad.link_customer(Ticket(ticket_id="OTO-BLANK", customer_ref="OBO-A"), {"OBO-A": "   "})
        self.assertIsInstance(blank_target, ManualReview)


if __name__ == "__main__":
    unittest.main()

