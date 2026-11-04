"""Offline contract/fixture tests for the P07 adapter."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from otobo_adapter import ContractUnavailableError, ManualReview, OTOBOAdapter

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

