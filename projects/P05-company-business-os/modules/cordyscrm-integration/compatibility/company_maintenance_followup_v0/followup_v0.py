"""Company OS: offline synthetic maintenance follow-up prioritization v0.

No network calls, credentials, production imports, or external dependencies.
The input JSON shapes are LOCAL FIXTURE DTOs, not asserted CordysCRM/OTOBO schemas.
"""
from __future__ import annotations
import argparse
import csv
import json
from datetime import date, datetime
from pathlib import Path
from collections import defaultdict
from typing import Any

STATES_OPEN = {"open", "pending"}  # Local fixture vocabulary, NOT OTOBO production state codes
STATES_CLOSED = {"closed"}
PRIORITIES = {"high", "normal", "low"}  # Local fixture vocabulary
RANKS = {"P1-优先联系": 0, "待人工核实": 1, "P2-正常跟进": 2, "P3-暂不需跟进": 3}


def _date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _record_fingerprint(t: dict) -> tuple:
    return tuple((k, json.dumps(t.get(k), ensure_ascii=False, sort_keys=True)) for k in
                 ("ticket_id", "customer_ref", "state", "priority", "followup_on", "updated_at"))


def build_followups(customers: list[dict], tickets: list[dict], as_of: date) -> tuple[list[dict], list[dict]]:
    """Generate rows and unmatched ticket evidence with conservative, transparent rules."""
    customer_map: dict[str, dict] = {}
    for c in customers:
        cid = c.get("customer_id")
        if not isinstance(cid, str) or not cid.strip():
            raise ValueError("CRM fixture customer_id missing/invalid; stop, do not guess")
        if cid in customer_map:
            raise ValueError(f"Duplicate CRM fixture customer_id: {cid}; stop, do not merge")
        customer_map[cid] = c

    by_customer: dict[str, list[dict]] = defaultdict(list)
    unmatched: list[dict] = []
    # No customer matching by name, similar spelling, phone, or model inference.
    for index, t in enumerate(tickets):
        tid = t.get("ticket_id")
        ref = t.get("customer_ref")
        if not isinstance(tid, str) or not tid.strip():
            unmatched.append({"input_index": index, "ticket_id": "[MISSING]", "customer_ref": ref or "[MISSING]", "reason": "工单标识缺失"})
        elif not isinstance(ref, str) or not ref.strip():
            unmatched.append({"input_index": index, "ticket_id": tid, "customer_ref": "[MISSING]", "reason": "客户关联标识缺失"})
        elif ref not in customer_map:
            unmatched.append({"input_index": index, "ticket_id": tid, "customer_ref": ref, "reason": "CRM 客户标识未匹配"})
        else:
            by_customer[ref].append(t)

    rows: list[dict] = []
    for cid, c in customer_map.items():
        original = by_customer.get(cid, [])
        by_id: dict[str, list[dict]] = defaultdict(list)
        for t in original:
            by_id[t["ticket_id"]].append(t)
        selected: list[dict] = []
        conflict_ids: list[str] = []
        duplicate_ids: list[str] = []
        for tid in sorted(by_id):
            versions = by_id[tid]
            signatures = {_record_fingerprint(t) for t in versions}
            if len(signatures) > 1:
                conflict_ids.append(tid)
                # Do not assume latest timestamp is authoritative or resolve conflicts silently.
                continue
            if len(versions) > 1:
                duplicate_ids.append(tid)
            selected.append(versions[0])

        issues: list[str] = []
        reasons: list[str] = []
        open_tickets: list[dict] = []
        closed_count = 0
        high_ids: list[str] = []
        overdue_ids: list[str] = []
        visible_tickets: list[str] = []
        if conflict_ids:
            issues.append("同工单多版本状态冲突：" + ",".join(conflict_ids) + "；未自动选定当前状态")
            reasons.append("工单冲突需核实")
            visible_tickets.extend(f"{tid}(冲突)" for tid in conflict_ids)
        if duplicate_ids:
            reasons.append("完全重复工单已去重：" + ",".join(duplicate_ids))
        for t in selected:
            tid = t["ticket_id"]
            state = t.get("state")
            pri = t.get("priority")
            followup_raw = t.get("followup_on")
            due = _date(followup_raw)
            updated_raw = t.get("updated_at")
            updated = _date(updated_raw)
            visible_tickets.append(f"{tid}({state or '未知'}/{pri or '未知'})")
            if state not in STATES_OPEN | STATES_CLOSED:
                issues.append(f"{tid} 状态未知或未映射")
                continue
            if not updated:
                issues.append(f"{tid} 数据更新时间缺失/无效")
            elif updated > as_of:
                issues.append(f"{tid} 数据更新时间位于未来")
            elif (as_of - updated).days > 14:
                issues.append(f"{tid} 数据较旧，当前状态待核实")
            if followup_raw not in (None, "") and due is None:
                issues.append(f"{tid} 跟进日期格式无效")
            if state in STATES_CLOSED:
                closed_count += 1
                if due is not None:
                    issues.append(f"{tid} 已关闭但仍存在跟进日期，需人工确认")
                continue
            open_tickets.append(t)
            if pri not in PRIORITIES:
                issues.append(f"{tid} 优先级缺失或未知")
            elif pri == "high":
                high_ids.append(tid)
            if followup_raw in (None, ""):
                issues.append(f"{tid} 跟进日期未提供（不推断逾期）")
            elif due and due < as_of:
                overdue_ids.append(tid)
            if due and due >= as_of:
                reasons.append(f"{tid} 已知跟进日期：{due.isoformat()}")
        if not original:
            issues.append("无关联工单；不代表无维保事项")
        if not selected and not conflict_ids:
            issues.append("缺少可核实工单状态")

        # Unknown status/priority, stale observations, and conflicts block trustworthy ranking.
        hard_uncertainty = (bool(conflict_ids) or not original or any(
            phrase in issue for issue in issues for phrase in
            ("状态未知", "优先级缺失", "数据更新时间缺失", "数据较旧", "位于未来", "日期格式无效", "已关闭但仍存在")))
        if hard_uncertainty:
            level = "待人工核实"
            reasons.append("数据不足或存在冲突，不能可信排序")
            action = "先核对工单关联、当前状态及缺失字段；确认后再安排跟进"
        elif high_ids or overdue_ids:
            level = "P1-优先联系"
            if high_ids:
                reasons.append("未解决且明确标为高优先级：" + ",".join(high_ids))
            if overdue_ids:
                reasons.append("未解决且明确跟进日期已过：" + ",".join(overdue_ids))
            action = "由负责人核实情况并优先联系客户；不要自动发送消息"
        elif open_tickets:
            level = "P2-正常跟进"
            if len(open_tickets) >= 2:
                reasons.append(f"有 {len(open_tickets)} 张未解决工单（不等于紧急）")
            else:
                reasons.append("有 1 张未解决工单；未发现高优先级或已知逾期依据")
            action = "核对未解决工单与下一步计划，按人工确认结果跟进"
        else:
            level = "P3-暂不需跟进"
            reasons.append("已关联工单均明确为已关闭，未发现待跟进依据")
            action = "暂不安排工单催办；维保合同与客户关系状态另行确认"

        status = f"已关联 {len(selected)} 张可去重工单；未解决 {len(open_tickets)}；已关闭 {closed_count}"
        if conflict_ids:
            status += f"；冲突 {len(conflict_ids)} 张未计数"
        status += "；维保合同有效性未提供"
        issues.append("需人工确认实际维保合同及客户负责人")
        rows.append({
            "customer_id": cid,
            "customer_name": c.get("customer_name") or "[未提供名称]",
            "service_known": status,
            "ticket_evidence": ", ".join(sorted(visible_tickets)) or "无已关联工单",
            "priority": level,
            "derived_reason": "；".join(dict.fromkeys(reasons)),
            "suggested_action": action,
            "review_needed": "；".join(dict.fromkeys(issues)),
            "provenance": "synthetic:CRM/" + cid + " ; synthetic:OTOBO/" + (",".join(sorted(by_id)) or "none"),
        })
    rows.sort(key=lambda row: (RANKS[row["priority"]], row["customer_id"]))
    return rows, unmatched


def _escape(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def write_reports(rows: list[dict], unmatched: list[dict], folder: Path, as_of: date) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    columns = ["customer_id", "customer_name", "service_known", "ticket_evidence", "priority", "derived_reason", "suggested_action", "review_needed", "provenance"]
    with (folder / "followup_list.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    with (folder / "unmatched_tickets.json").open("w", encoding="utf-8") as f:
        json.dump(unmatched, f, indent=2, ensure_ascii=False)
    lines = ["# 维保客户跟进优先级清单 v0（合成数据，仅内部演示）", "",
             f"核对日期：{as_of.isoformat()}（固定测试基准日，非生产时间）", "",
             "**注意：** 客户、工单、服务状态均是模拟数据。优先级是离线规则推导，不是业务系统中的既有优先级；建议动作必须人工复核。", "",
             "| 客户标识 | 已知服务情况 | 关联工单与状态 | 跟进优先级 | 推导依据 | 建议动作 | 待人工确认 | 来源 |",
             "|---|---|---|---|---|---|---|---|"]
    for row in rows:
        vals = [row[k] for k in ("customer_id", "service_known", "ticket_evidence", "priority", "derived_reason", "suggested_action", "review_needed", "provenance")]
        lines.append("| " + " | ".join(map(_escape, vals)) + " |")
    lines += ["", "## 未匹配工单（不自动猜测客户关系）", ""]
    if unmatched:
        for t in unmatched:
            lines.append(f"- `{_escape(t['ticket_id'])}`：{_escape(t['reason'])}（输入行 {t['input_index']}；关联标识 {_escape(t['customer_ref'])}）")
    else:
        lines.append("无")
    lines += ["", "## 解释与边界", "", "- 客户和工单只按合成样例中的明确 `customer_id` 与 `customer_ref` 关联，不按客户名称猜测。", "- `P1/P2/P3/待人工核实` 是本脚本的演示规则，不是 CordysCRM 或 OTOBO 的官方业务字段、状态或 SLA。", "- 旧数据、工单冲突、关键字段缺失均显式提示，不擅自取最新或当作正常。", "- 不代表已确认维保合同有效、应收款或具体回款日期。", "- 无 API 调用、定时任务、外部依赖或自动消息发送。", ""]
    (folder / "followup_list.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetic CRM/OTOBO maintenance follow-up list, fully offline")
    parser.add_argument("--customers", type=Path, required=True)
    parser.add_argument("--tickets", type=Path, required=True)
    parser.add_argument("--as-of", default="2026-10-27", type=date.fromisoformat)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    customers = json.loads(args.customers.read_text(encoding="utf-8"))
    tickets = json.loads(args.tickets.read_text(encoding="utf-8"))
    if not isinstance(customers, list) or not isinstance(tickets, list):
        raise ValueError("Fixture JSON must contain arrays")
    rows, unmatched = build_followups(customers, tickets, args.as_of)
    write_reports(rows, unmatched, args.output_dir, args.as_of)
    print(json.dumps({"customers": len(rows), "ticket_rows": len(tickets), "unmatched": len(unmatched), "priority_counts": {p: sum(row['priority'] == p for row in rows) for p in RANKS}}, ensure_ascii=False))

if __name__ == "__main__":
    main()
