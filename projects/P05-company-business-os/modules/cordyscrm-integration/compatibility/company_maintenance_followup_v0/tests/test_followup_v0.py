"""Deterministic tests, entirely synthetic and fully offline."""
import copy
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from followup_v0 import build_followups, write_reports

AS_OF = date(2026, 10, 27)
CUSTOMERS = json.loads((ROOT / "fixtures" / "customers.json").read_text(encoding="utf-8"))
TICKETS = json.loads((ROOT / "fixtures" / "tickets.json").read_text(encoding="utf-8"))


def run(customers=None, tickets=None):
    rows, unmatched = build_followups(CUSTOMERS if customers is None else customers,
                                      TICKETS if tickets is None else tickets, AS_OF)
    return {r["customer_id"]: r for r in rows}, unmatched


class FollowupTest(unittest.TestCase):
    def test_01_unresolved_high_priority(self):
        rows, _ = run()
        self.assertEqual(rows["C001"]["priority"], "P1-优先联系")
        self.assertIn("T101", rows["C001"]["derived_reason"])
        self.assertIn("T101", rows["C001"]["ticket_evidence"])

    def test_02_multiple_unresolved_tickets(self):
        rows, _ = run()
        self.assertEqual(rows["C002"]["priority"], "P2-正常跟进")
        self.assertIn("2 张未解决", rows["C002"]["derived_reason"])
        self.assertIn("T201", rows["C002"]["ticket_evidence"])
        self.assertIn("T202", rows["C002"]["ticket_evidence"])

    def test_03_normal_ticket_with_confirmed_followup(self):
        rows, _ = run()
        self.assertEqual(rows["C003"]["priority"], "P2-正常跟进")
        self.assertIn("2026-10-28", rows["C003"]["derived_reason"])

    def test_04_missing_association_and_no_linked_ticket(self):
        rows, unmatched = run()
        self.assertEqual(rows["C004"]["priority"], "待人工核实")
        self.assertIn("无关联工单", rows["C004"]["review_needed"])
        self.assertEqual(len(unmatched), 2)
        self.assertEqual({t["reason"] for t in unmatched}, {"客户关联标识缺失", "CRM 客户标识未匹配"})
        self.assertNotIn("T-ORPHAN-1", " ".join(row["ticket_evidence"] for row in rows.values()))

    def test_05_missing_priority_and_followup_never_assume_emergency(self):
        rows, _ = run()
        self.assertEqual(rows["C005"]["priority"], "待人工核实")
        self.assertIn("优先级缺失", rows["C005"]["review_needed"])
        self.assertIn("跟进日期未提供", rows["C005"]["review_needed"])
        self.assertNotIn("逾期", rows["C005"]["derived_reason"])

    def test_06_identical_ticket_deduplicated(self):
        rows, _ = run()
        self.assertEqual(rows["C006"]["priority"], "P3-暂不需跟进")
        self.assertIn("已关联 1 张", rows["C006"]["service_known"])
        self.assertIn("完全重复工单已去重：T601", rows["C006"]["derived_reason"])

    def test_07_due_today_not_overdue(self):
        rows, _ = run()
        self.assertEqual(rows["C007"]["priority"], "P2-正常跟进")
        self.assertNotIn("已过", rows["C007"]["derived_reason"])

    def test_08_conflicting_versions_not_auto_resolved(self):
        rows, _ = run()
        self.assertEqual(rows["C008"]["priority"], "待人工核实")
        self.assertIn("T801(冲突)", rows["C008"]["ticket_evidence"])
        self.assertIn("未自动选定", rows["C008"]["review_needed"])
        self.assertIn("冲突 1 张未计数", rows["C008"]["service_known"])

    def test_09_stale_snapshot_flagged(self):
        rows, _ = run()
        self.assertEqual(rows["C009"]["priority"], "待人工核实")
        self.assertIn("数据较旧", rows["C009"]["review_needed"])

    def test_10_confirmed_overdue_open_ticket(self):
        rows, _ = run()
        self.assertEqual(rows["C010"]["priority"], "P1-优先联系")
        self.assertIn("已过", rows["C010"]["derived_reason"])

    def test_11_missing_state_cannot_score_low_or_high(self):
        sample = [{"ticket_id":"T001","customer_ref":"C001","state":None,"priority":"high","updated_at":"2026-10-26"}]
        rows, _ = run(CUSTOMERS[:1], sample)
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertIn("状态未知", rows["C001"]["review_needed"])

    def test_12_conflicting_customer_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            run([CUSTOMERS[0], dict(CUSTOMERS[0])], [])

    def test_13_no_name_fuzzy_join(self):
        rows, unmatched = run([{"customer_id":"C001","customer_name":"模拟医院甲"}],
                               [{"ticket_id":"TX","customer_name":"模拟医院甲","state":"open","priority":"high"}])
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertEqual(unmatched[0]["reason"], "客户关联标识缺失")

    def test_14_invalid_followup_date_not_assumed(self):
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"tomorrow","updated_at":"2026-10-26"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertIn("日期格式无效", rows["C001"]["review_needed"])

    def test_15_unknown_state_value_not_closed(self):
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"unknown-new-state","priority":"normal","updated_at":"2026-10-26"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertIn("状态未知", rows["C001"]["review_needed"])

    def test_16_closed_ticket_with_followup_date_needs_review(self):
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"closed","priority":"normal","followup_on":"2026-10-28","updated_at":"2026-10-26"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertIn("已关闭但仍存在", rows["C001"]["review_needed"])

    def test_17_pure_input_and_outputs(self):
        c0, t0 = copy.deepcopy(CUSTOMERS), copy.deepcopy(TICKETS)
        rows, unmatched = build_followups(CUSTOMERS, TICKETS, AS_OF)
        self.assertEqual(c0, CUSTOMERS)
        self.assertEqual(t0, TICKETS)
        with tempfile.TemporaryDirectory() as tmp:
            write_reports(rows, unmatched, Path(tmp), AS_OF)
            md = (Path(tmp)/"followup_list.md").read_text(encoding="utf-8")
            csv_text = (Path(tmp)/"followup_list.csv").read_text(encoding="utf-8-sig")
            self.assertIn("合成数据", md)
            self.assertIn("C001", csv_text)
            self.assertIn("T-ORPHAN-2", md)
            self.assertNotIn("未定义客户真实数据", md)

    def test_18_deterministic_priority_and_order(self):
        rows1, orphan1 = build_followups(CUSTOMERS, TICKETS, AS_OF)
        rows2, orphan2 = build_followups(CUSTOMERS, TICKETS, AS_OF)
        self.assertEqual(rows1, rows2)
        self.assertEqual(orphan1, orphan2)
        self.assertEqual([r["priority"] for r in rows1[:2]], ["P1-优先联系"]*2)
        self.assertEqual(len(rows1), 10)

if __name__ == "__main__":
    unittest.main(verbosity=2)
