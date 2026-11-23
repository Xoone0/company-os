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

    def test_19_s9_7_future_updated_at_needs_review(self):
        """第 9 节第 7 条：更新时间晚于基准日时转人工核实。"""
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"2026-10-29","updated_at":"2026-10-28"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertIn("T001 数据更新时间位于未来", rows["C001"]["review_needed"])

    def test_20_s9_7_updated_on_as_of_day_is_not_future(self):
        """第 9 节第 7 条：更新时间等于基准日时不算未来。"""
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"2026-10-29","updated_at":"2026-10-27"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "P2-正常跟进")
        self.assertNotIn("位于未来", rows["C001"]["review_needed"])

    def test_21_s9_7_fourteen_days_old_is_still_p2(self):
        """第 9 节第 7 条：14 天阈值的边界，正好 14 天时为 P2。"""
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"2026-10-29","updated_at":"2026-10-13"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "P2-正常跟进")
        self.assertNotIn("数据较旧", rows["C001"]["review_needed"])

    def test_22_s9_7_fifteen_days_old_needs_review(self):
        """第 9 节第 7 条：14 天阈值的边界，15 天时转人工核实。"""
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"2026-10-29","updated_at":"2026-10-12"}]
        rows, _ = run(CUSTOMERS[:1], t)
        self.assertEqual(rows["C001"]["priority"], "待人工核实")
        self.assertIn("T001 数据较旧", rows["C001"]["review_needed"])

    def test_23_s9_engine_note_missing_ticket_id_goes_to_unmatched(self):
        """第 9 节末段：引擎的「工单标识缺失」分支，只有直接调用引擎才会触发。"""
        for ticket_id in (None, "", "   ", 7):
            with self.subTest(ticket_id=ticket_id):
                t = [{"ticket_id":ticket_id,"customer_ref":"C001","state":"open","priority":"high","followup_on":"2026-10-29","updated_at":"2026-10-26"}]
                rows, unmatched = run(CUSTOMERS[:1], t)
                self.assertEqual(unmatched, [{"input_index":0,"ticket_id":"[MISSING]","customer_ref":"C001","reason":"工单标识缺失"}])
                self.assertEqual(rows["C001"]["ticket_evidence"], "无已关联工单")
                self.assertEqual(rows["C001"]["priority"], "待人工核实")
        _, unmatched = run(CUSTOMERS[:1], [{"state":"open"}])
        self.assertEqual(unmatched, [{"input_index":0,"ticket_id":"[MISSING]","customer_ref":"[MISSING]","reason":"工单标识缺失"}])

    def test_24_finding_3_timestamp_updated_at_goes_to_manual_review(self):
        """第 8 节发现 3：带时分秒的 updated_at 被判为缺失/无效并安全转入待人工核实。"""
        for ts in ("2026-10-26 12:00:00", "2026-10-26T12:00:00", "2026-10-26T12:00:00Z"):
            with self.subTest(updated_at=ts):
                t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"2026-10-29","updated_at":ts}]
                rows, _ = run(CUSTOMERS[:1], t)
                self.assertEqual(rows["C001"]["priority"], "待人工核实")
                self.assertIn("T001 数据更新时间缺失/无效", rows["C001"]["review_needed"])

    def test_25_finding_3_timestamp_followup_on_goes_to_manual_review(self):
        """第 8 节发现 3：带时分秒的 followup_on 被判为日期格式无效并安全转入待人工核实。"""
        for ts in ("2026-10-29 09:30:00", "2026-10-29T09:30:00"):
            with self.subTest(followup_on=ts):
                t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":ts,"updated_at":"2026-10-26"}]
                rows, _ = run(CUSTOMERS[:1], t)
                self.assertEqual(rows["C001"]["priority"], "待人工核实")
                self.assertIn("T001 跟进日期格式无效", rows["C001"]["review_needed"])

    def test_26_finding_5_whitespace_customer_name_is_retained(self):
        """第 8 节发现 5：纯空白客户名未被视作缺失，原样保留而非显示 [未提供名称]。"""
        t = [{"ticket_id":"T001","customer_ref":"C001","state":"open","priority":"normal","followup_on":"2026-10-29","updated_at":"2026-10-26"}]
        rows, _ = run([{"customer_id":"C001","customer_name":"   "}], t)
        self.assertEqual(rows["C001"]["customer_name"], "   ")
        self.assertNotEqual(rows["C001"]["customer_name"], "[未提供名称]")


if __name__ == "__main__":
    unittest.main(verbosity=2)
