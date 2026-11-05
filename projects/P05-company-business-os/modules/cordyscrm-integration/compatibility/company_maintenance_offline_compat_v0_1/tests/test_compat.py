"""Tests only synthetic mapping to existing offline v0; no production adapters."""
from __future__ import annotations
import copy
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from compat import (OfflineContractError, build_synthetic_report, load_original_engine,
                    read_local_synthetic_json, write_synthetic_outputs, UNKNOWN_CUSTOMER_PREFIX)


def docs():
    return tuple(read_local_synthetic_json(HERE.parents[5] / "tests" / "fixtures" / "maintenance" / n) for n in
                 ("crm_customer_list.json", "otobo_ticket_search.json", "mapping.json", "crosswalk.json"))


class OfflineCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = load_original_engine(HERE.parent / "company_maintenance_followup_v0" / "followup_v0.py")
        cls.as_of = date(2026, 10, 27)

    def calc(self, args=None):
        return build_synthetic_report(*(copy.deepcopy(args or docs())), self.core, self.as_of)

    def test_01_crm_list_normal(self):
        r = self.calc()
        self.assertEqual(len(r.customers), 6)
        self.assertEqual(r.customers[0], {"customer_id": "CRM-FAKE-01", "customer_name": "模拟医院甲"})

    def test_02_otobo_multiple_tickets(self):
        r = self.calc()
        row = next(x for x in r.rows if x["customer_id"] == "CRM-FAKE-02")
        self.assertIn("未解决 2", row["service_known"])
        self.assertIn("OTO-FAKE-201", row["ticket_evidence"])
        self.assertIn("OTO-FAKE-202", row["ticket_evidence"])

    def test_03_crosswalk_joins_different_identifier_namespaces(self):
        r = self.calc()
        self.assertEqual(r.mapping_evidence[0]["otobo_demo_customer_ref"], "OBO-FAKE-A")
        self.assertEqual(r.mapping_evidence[0]["mapped_crm_demo_id"], "CRM-FAKE-01")
        self.assertEqual(next(x for x in r.rows if x["customer_id"] == "CRM-FAKE-01")["priority"], "P1-优先联系")

    def test_04_no_crosswalk_no_implicit_matching(self):
        a=list(copy.deepcopy(docs()))
        a[3]["pairs"] = []
        r=self.calc(a)
        self.assertEqual(len(r.unmatched), len(r.tickets))
        self.assertTrue(all(t["customer_ref"].startswith(UNKNOWN_CUSTOMER_PREFIX) for t in r.tickets))
        self.assertTrue(all(row["priority"] == "待人工核实" for row in r.rows))

    def test_05_unmapped_customer_quarantined(self):
        r=self.calc()
        self.assertEqual(len(r.unmatched), 1)
        self.assertEqual(r.unmatched[0]["ticket_id"], "OTO-FAKE-ORPHAN")
        self.assertEqual(r.unmatched[0]["source_otobo_customer_ref"], "OBO-FAKE-MISSING")
        self.assertIn("不可推断", r.unmatched[0]["reason"])

    def test_06_unknown_state_stays_unknown(self):
        r=self.calc()
        row=next(x for x in r.rows if x["customer_id"] == "CRM-FAKE-05")
        self.assertEqual(row["priority"], "待人工核实")
        self.assertIn("状态未知", row["review_needed"])
        self.assertIsNone(next(t for t in r.tickets if t["ticket_id"] == "OTO-FAKE-501")["state"])

    def test_07_missing_state_stays_unknown(self):
        a=list(copy.deepcopy(docs()))
        a[1]["demo_ticket_records"][0].pop("demo_ticket_state")
        r=self.calc(a)
        self.assertEqual(next(x for x in r.rows if x["customer_id"]=="CRM-FAKE-01")["priority"], "待人工核实")
        self.assertTrue(any(w["kind"] == "state_unknown" for w in r.warnings))

    def test_08_missing_priority_never_assumed_high(self):
        a=list(copy.deepcopy(docs()))
        a[1]["demo_ticket_records"][0].pop("demo_ticket_priority")
        r=self.calc(a)
        self.assertEqual(next(x for x in r.rows if x["customer_id"]=="CRM-FAKE-01")["priority"], "待人工核实")
        self.assertTrue(any(w["kind"] == "priority_unknown" for w in r.warnings))

    def test_09_missing_followup_never_inferred(self):
        a=list(copy.deepcopy(docs()))
        a[1]["demo_ticket_records"][0].pop("demo_followup_day")
        r=self.calc(a)
        t=next(x for x in r.tickets if x["ticket_id"]=="OTO-FAKE-101")
        self.assertIsNone(t["followup_on"])
        self.assertTrue(any(w["kind"] == "followup_date_missing" for w in r.warnings))

    def test_10_duplicate_exact_ticket_deduped(self):
        r=self.calc()
        row=next(x for x in r.rows if x["customer_id"] == "CRM-FAKE-06")
        self.assertIn("已关联 1", row["service_known"])
        self.assertIn("已去重", row["derived_reason"])
        self.assertEqual(row["priority"], "P3-暂不需跟进")

    def test_11_same_ticket_conflicting_version_requires_review(self):
        a=list(copy.deepcopy(docs()))
        ticket=copy.deepcopy(a[1]["demo_ticket_records"][1]); ticket["demo_ticket_state"]="fake_work_closed"
        a[1]["demo_ticket_records"].append(ticket)
        r=self.calc(a)
        row=next(x for x in r.rows if x["customer_id"]=="CRM-FAKE-02")
        self.assertEqual(row["priority"], "待人工核实")
        self.assertIn("冲突", row["review_needed"])

    def test_12_no_tickets_client_is_not_normal(self):
        r=self.calc()
        row=next(x for x in r.rows if x["customer_id"]=="CRM-FAKE-04")
        self.assertEqual(row["priority"], "待人工核实")
        self.assertIn("无关联工单", row["review_needed"])

    def test_13_markdown_and_csv_exports_and_trace(self):
        r=self.calc()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            write_synthetic_outputs(r,self.core,d,self.as_of)
            self.assertTrue((d / "followup_list.md").read_text(encoding="utf-8").startswith("# 维保客户跟进"))
            self.assertTrue((d / "followup_list.csv").read_bytes().startswith(b"\xef\xbb\xbf"))
            audit=json.loads((d/"mapping_evidence.json").read_text(encoding="utf-8"))
            self.assertEqual(audit["cross_system_real_customer_join"],"UNVERIFIED")
            self.assertEqual(len(audit["records"]),len(r.tickets))

    def test_14_synthetic_api_error_is_not_business_result(self):
        a=list(copy.deepcopy(docs()))
        a[0]["error"]={"message":"test api unavailable"}
        with self.assertRaisesRegex(OfflineContractError,"reports an error"):
            self.calc(a)

    def test_15_otobo_error_is_not_business_result(self):
        a=list(copy.deepcopy(docs()))
        a[1]["error"]={"message":"test timeout"}
        with self.assertRaisesRegex(OfflineContractError,"reports an error"):
            self.calc(a)

    def test_16_untrusted_fixture_marker_rejected(self):
        a=list(copy.deepcopy(docs()))
        a[1].pop("_fixture_marker")
        with self.assertRaisesRegex(OfflineContractError,"synthetic-only marker"):
            self.calc(a)

    def test_17_invalid_crm_total_rejected(self):
        a=list(copy.deepcopy(docs()))
        a[0]["total"]=0
        with self.assertRaisesRegex(OfflineContractError,"total"):
            self.calc(a)

    def test_18_missing_crm_customer_id_rejected(self):
        a=list(copy.deepcopy(docs()))
        a[0]["items"][0].pop("demo_crm_key")
        with self.assertRaisesRegex(OfflineContractError,"required source field"):
            self.calc(a)

    def test_19_ambiguous_crosswalk_rejected(self):
        a=list(copy.deepcopy(docs()))
        a[3]["pairs"].append({"crm_demo_id":"CRM-FAKE-02", "otobo_demo_ref":"OBO-FAKE-A", "source_note":"fictional_explicit_link"})
        with self.assertRaisesRegex(OfflineContractError,"duplicate/ambiguous"):
            self.calc(a)

    def test_20_missing_ticket_id_rejected(self):
        a=list(copy.deepcopy(docs()))
        a[1]["demo_ticket_records"][0].pop("demo_ticket_key")
        with self.assertRaisesRegex(OfflineContractError,"required source field"):
            self.calc(a)

    def test_21_same_ticket_conflicting_customer_rejected(self):
        a=list(copy.deepcopy(docs()))
        ticket=copy.deepcopy(a[1]["demo_ticket_records"][0]); ticket["demo_otobo_customer_key"]="OBO-FAKE-B"
        a[1]["demo_ticket_records"].append(ticket)
        with self.assertRaisesRegex(OfflineContractError,"conflicting customer owner"):
            self.calc(a)

    def test_22_refuse_promoting_synthetic_map_to_verified(self):
        a=list(copy.deepcopy(docs()))
        a[2]["mapping_evidence"]="REAL_API_VERIFIED"
        with self.assertRaisesRegex(OfflineContractError,"synthetic-test field mappings"):
            self.calc(a)

    def test_23_missing_update_time_does_not_look_current(self):
        a=list(copy.deepcopy(docs()))
        a[1]["demo_ticket_records"][0].pop("demo_record_update_day")
        r=self.calc(a)
        row=next(x for x in r.rows if x["customer_id"]=="CRM-FAKE-01")
        self.assertEqual(row["priority"],"待人工核实")
        self.assertIn("数据更新时间缺失",row["review_needed"])

    def test_24_unknown_priority_value_not_promoted(self):
        a=list(copy.deepcopy(docs()))
        a[1]["demo_ticket_records"][0]["demo_ticket_priority"]="fake_level_unconfigured"
        r=self.calc(a)
        self.assertEqual(next(x for x in r.rows if x["customer_id"]=="CRM-FAKE-01")["priority"],"待人工核实")
        self.assertTrue(any(w["kind"]=="priority_unknown" for w in r.warnings))

    def test_25_s9_3_non_string_crm_name_rejected(self):
        """第 9 节第 3 条：CRM 可选字段不是字符串时拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[0]["items"][0]["demo_crm_label"]=123
        with self.assertRaisesRegex(OfflineContractError,"CRM row 0: source field 'demo_crm_label' must be a string or null"):
            self.calc(a)

    def test_26_s9_3_non_string_otobo_optional_fields_rejected(self):
        """第 9 节第 3 条：OTOBO 可选字段不是字符串时拒绝。"""
        for field in ("demo_otobo_customer_key", "demo_ticket_state", "demo_ticket_priority",
                      "demo_followup_day", "demo_record_update_day"):
            with self.subTest(field=field):
                a=list(copy.deepcopy(docs()))
                a[1]["demo_ticket_records"][0][field]=123
                with self.assertRaisesRegex(OfflineContractError,f"OTOBO row 0: source field '{field}' must be a string or null"):
                    self.calc(a)

    def test_27_s9_4_duplicate_crm_customer_id_rejected(self):
        """第 9 节第 4 条：重复的 CRM 客户 ID 被兼容层拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[0]["items"].append(copy.deepcopy(a[0]["items"][0]))
        a[0]["total"]=len(a[0]["items"])
        with self.assertRaisesRegex(OfflineContractError,"duplicate customer ID 'CRM-FAKE-01'"):
            self.calc(a)

    def test_28_s9_4_reserved_prefix_customer_id_rejected(self):
        """第 9 节第 4 条：占用保留前缀的客户 ID 被兼容层拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[0]["items"][0]["demo_crm_key"]=UNKNOWN_CUSTOMER_PREFIX+"OBO-FAKE-A"
        with self.assertRaisesRegex(OfflineContractError,"reserved unmapped marker"):
            self.calc(a)

    def test_29_s9_5_crosswalk_rule_evidence_mismatch_rejected(self):
        """第 9 节第 5 条：对应表的 rule_evidence 不符时拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[3]["rule_evidence"]="REAL_CUSTOMER_LINK_CLAIMED"
        with self.assertRaisesRegex(OfflineContractError,"no approved mapping evidence"):
            self.calc(a)

    def test_30_s9_5_crosswalk_source_note_mismatch_rejected(self):
        """第 9 节第 5 条：对应表某行的 source_note 不符时拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[3]["pairs"][1]["source_note"]="claimed_real_link"
        with self.assertRaisesRegex(OfflineContractError,"crosswalk row 1: unsupported/non-synthetic link"):
            self.calc(a)

    def test_31_s9_5_crosswalk_unknown_crm_customer_rejected(self):
        """第 9 节第 5 条：对应表指向不存在的 CRM 客户时拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[3]["pairs"].append({"crm_demo_id":"CRM-FAKE-NOT-LISTED", "otobo_demo_ref":"OBO-FAKE-Z", "source_note":"fictional_explicit_link"})
        with self.assertRaisesRegex(OfflineContractError,"CRM customer 'CRM-FAKE-NOT-LISTED' missing"):
            self.calc(a)

    def test_32_s9_6_mapping_target_state_outside_vocabulary_rejected(self):
        """第 9 节第 6 条：映射的目标状态不在本地词表内时拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[2]["local_state_values"]["fake_work_open"]="resolved"
        with self.assertRaisesRegex(OfflineContractError,"invalid target state or priority"):
            self.calc(a)

    def test_33_s9_6_mapping_target_priority_outside_vocabulary_rejected(self):
        """第 9 节第 6 条：映射的目标优先级不在本地词表内时拒绝。"""
        a=list(copy.deepcopy(docs()))
        a[2]["local_priority_values"]["fake_level_urgent"]="critical"
        with self.assertRaisesRegex(OfflineContractError,"invalid target state or priority"):
            self.calc(a)


if __name__ == "__main__":
    unittest.main()
