"""Company OS isolated, SYNTHETIC-ONLY CRM/OTOBO DTO compatibility layer.

NOT a production API client; no requests, auth, sockets, or external dependencies.
The field names here are invented fixture labels, not verified backend fields.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import importlib.util
import json
from pathlib import Path
from typing import Any

FIXTURE_MARKER = "COMPANY_OS_SYNTHETIC_ONLY_V0"
UNKNOWN_CUSTOMER_PREFIX = "__UNMAPPED_SYNTHETIC_OTOBOKEY__/"
LOCAL_STATUSES = {"open", "pending", "closed"}
LOCAL_PRIORITIES = {"high", "normal", "low"}


class OfflineContractError(ValueError):
    """Invalid synthetic input, ambiguous contract, or fixture API failure."""


@dataclass(frozen=True)
class Result:
    customers: list[dict]
    tickets: list[dict]
    rows: list[dict]
    unmatched: list[dict]
    mapping_evidence: list[dict]
    warnings: list[dict]


def _require_synthetic(payload: Any, label: str) -> dict:
    if not isinstance(payload, dict) or payload.get("_fixture_marker") != FIXTURE_MARKER:
        raise OfflineContractError(f"{label}: must carry verified local synthetic-only marker")
    if "error" in payload or payload.get("status") in ("error", "ERROR", "failed"):
        raise OfflineContractError(f"{label}: synthetic adapter reports an error; refuse to generate business report")
    return payload


def _required_string(obj: dict, key: str, label: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise OfflineContractError(f"{label}: required source field {key!r} missing/invalid")
    return value.strip()


def _optional_string(obj: dict, key: str, label: str) -> str | None:
    value = obj.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise OfflineContractError(f"{label}: source field {key!r} must be a string or null")
    return value


def _mapping_config(cfg: Any) -> dict:
    cfg = _require_synthetic(cfg, "mapping config")
    if cfg.get("mapping_evidence") != "SYNTHETIC_TEST_FIELDS_ONLY":
        raise OfflineContractError("mapping config: only synthetic-test field mappings are authorized")
    crm = cfg.get("crm_fields")
    oto = cfg.get("otobo_fields")
    states = cfg.get("local_state_values")
    priorities = cfg.get("local_priority_values")
    if not isinstance(crm, dict) or not isinstance(oto, dict):
        raise OfflineContractError("mapping config: CRM/OTOBO mapping tables required")
    if not all(isinstance(crm.get(k), str) and crm[k] for k in ("customer_id", "customer_name")):
        raise OfflineContractError("mapping config: incomplete CRM source field mapping")
    required = ("ticket_id", "otobo_customer_ref", "state", "priority", "followup_on", "updated_at")
    if not all(isinstance(oto.get(k), str) and oto[k] for k in required):
        raise OfflineContractError("mapping config: incomplete OTOBO source field mapping")
    if not isinstance(states, dict) or not isinstance(priorities, dict):
        raise OfflineContractError("mapping config: explicit local state/priority mappings required")
    if not set(states.values()).issubset(LOCAL_STATUSES) or not set(priorities.values()).issubset(LOCAL_PRIORITIES):
        raise OfflineContractError("mapping config: invalid target state or priority")
    for name, table in (("states", states), ("priorities", priorities)):
        if not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in table.items()):
            raise OfflineContractError(f"mapping config: bad {name} table")
    return cfg


def _crosswalk(crosswalk: Any, customer_ids: set[str]) -> dict[str, str]:
    crosswalk = _require_synthetic(crosswalk, "crosswalk")
    if crosswalk.get("rule_evidence") != "EXPLICIT_SYNTHETIC_CROSSWALK_ONLY":
        raise OfflineContractError("crosswalk: no approved mapping evidence")
    pairs = crosswalk.get("pairs")
    if not isinstance(pairs, list):
        raise OfflineContractError("crosswalk: pairs must be a list")
    by_otobo: dict[str, str] = {}
    for i, p in enumerate(pairs):
        if not isinstance(p, dict) or p.get("source_note") != "fictional_explicit_link":
            raise OfflineContractError(f"crosswalk row {i}: unsupported/non-synthetic link")
        cid = _required_string(p, "crm_demo_id", f"crosswalk row {i}")
        ref = _required_string(p, "otobo_demo_ref", f"crosswalk row {i}")
        if cid not in customer_ids:
            raise OfflineContractError(f"crosswalk row {i}: CRM customer {cid!r} missing")
        if ref in by_otobo:
            raise OfflineContractError(f"crosswalk row {i}: duplicate/ambiguous OTOBO customer link {ref!r}")
        by_otobo[ref] = cid
    return by_otobo


def _read_crm(payload: Any, cfg: dict) -> list[dict]:
    payload = _require_synthetic(payload, "CRM input")
    items, total = payload.get("items"), payload.get("total")
    # items/total outer keys are supported by the 2026-10-26 historical customer.list report.
    # Object fields below are synthetic only, not verified CordysCRM response fields.
    if not isinstance(items, list) or type(total) is not int or total < len(items):
        raise OfflineContractError("CRM: items must be a list and total must be an integer >= item count")
    ids: set[str] = set()
    out: list[dict] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise OfflineContractError(f"CRM row {i}: expected synthetic object")
        cid = _required_string(item, cfg["crm_fields"]["customer_id"], f"CRM row {i}")
        if cid.startswith(UNKNOWN_CUSTOMER_PREFIX):
            raise OfflineContractError("CRM: reserved unmapped marker cannot be used as a customer ID")
        if cid in ids:
            raise OfflineContractError(f"CRM row {i}: duplicate customer ID {cid!r}")
        ids.add(cid)
        name = _optional_string(item, cfg["crm_fields"]["customer_name"], f"CRM row {i}")
        out.append({"customer_id": cid, "customer_name": name})
    return out


def _read_otobo(payload: Any, cfg: dict, crosswalk: dict[str, str]) -> tuple[list[dict], list[dict], list[dict]]:
    payload = _require_synthetic(payload, "OTOBO input")
    records = payload.get("demo_ticket_records")
    if not isinstance(records, list):
        raise OfflineContractError("OTOBO: demo_ticket_records must be a list (synthetic envelope only)")
    out, evidence, warnings = [], [], []
    seen_ticket_owners: dict[str, str | None] = {}
    f = cfg["otobo_fields"]
    for i, item in enumerate(records):
        if not isinstance(item, dict):
            raise OfflineContractError(f"OTOBO row {i}: expected synthetic object")
        tid = _required_string(item, f["ticket_id"], f"OTOBO row {i}")
        raw_ref = _optional_string(item, f["otobo_customer_ref"], f"OTOBO row {i}")
        if tid in seen_ticket_owners and seen_ticket_owners[tid] != raw_ref:
            raise OfflineContractError(f"OTOBO row {i}: same ticket identifier with conflicting customer owner; refuse cross-customer merge")
        seen_ticket_owners[tid] = raw_ref
        cid = crosswalk.get(raw_ref) if raw_ref is not None else None
        # Never match raw OTOBO IDs to CRM IDs by apparent equality or customer names.
        customer_ref = cid if cid else UNKNOWN_CUSTOMER_PREFIX + (raw_ref or "missing")
        raw_state = _optional_string(item, f["state"], f"OTOBO row {i}")
        raw_priority = _optional_string(item, f["priority"], f"OTOBO row {i}")
        state = cfg["local_state_values"].get(raw_state) if raw_state else None
        pri = cfg["local_priority_values"].get(raw_priority) if raw_priority else None
        followup = _optional_string(item, f["followup_on"], f"OTOBO row {i}")
        updated = _optional_string(item, f["updated_at"], f"OTOBO row {i}")
        # The existing v0 engine marks unknown fields; don't substitute defaults.
        out.append({"ticket_id": tid, "customer_ref": customer_ref, "state": state,
                    "priority": pri, "followup_on": followup, "updated_at": updated})
        evidence.append({"record_index": i, "source": "synthetic:OTOBO/" + tid,
                         "otobo_demo_customer_ref": raw_ref,
                         "mapped_crm_demo_id": cid,
                         "crosswalk_evidence": "explicit_synthetic" if cid else "unmapped",
                         "source_state": raw_state, "mapped_local_state": state,
                         "source_priority": raw_priority, "mapped_local_priority": pri})
        if cid is None:
            warnings.append({"record_index": i, "ticket_id": tid, "kind": "customer_crosswalk_missing", "source_ref": raw_ref})
        if state is None:
            warnings.append({"record_index": i, "ticket_id": tid, "kind": "state_unknown", "raw_value": raw_state})
        if pri is None:
            warnings.append({"record_index": i, "ticket_id": tid, "kind": "priority_unknown", "raw_value": raw_priority})
        if followup is None:
            warnings.append({"record_index": i, "ticket_id": tid, "kind": "followup_date_missing"})
    return out, evidence, warnings


def load_original_engine(original_v0_py: Path):
    """Load the PRE-EXISTING v0 engine from explicit path, never duplicate/modify it."""
    path = Path(original_v0_py).resolve(strict=True)
    if path.name != "followup_v0.py":
        raise OfflineContractError("expected existing followup_v0.py path")
    spec = importlib.util.spec_from_file_location("maintenance_original_v0_readonly", path)
    if spec is None or spec.loader is None:
        raise OfflineContractError("existing v0 engine cannot load")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_synthetic_report(crm_payload: dict, otobo_payload: dict, cfg: dict, crosswalk_doc: dict,
                           original_engine, as_of: date) -> Result:
    cfg = _mapping_config(cfg)
    customers = _read_crm(crm_payload, cfg)
    xwalk = _crosswalk(crosswalk_doc, {x["customer_id"] for x in customers})
    tickets, evidence, warnings = _read_otobo(otobo_payload, cfg, xwalk)
    rows, unmatched = original_engine.build_followups(customers, tickets, as_of)
    for item in unmatched:
        idx = item.get("input_index")
        if isinstance(idx, int) and idx < len(evidence) and evidence[idx]["crosswalk_evidence"] == "unmapped":
            item["reason"] = "离线对应表没有确认该工单客户关系；不可推断客户归属"
            item["source_otobo_customer_ref"] = evidence[idx]["otobo_demo_customer_ref"]
    return Result(customers, tickets, rows, unmatched, evidence, warnings)


def read_local_synthetic_json(path: Path) -> dict:
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    return _require_synthetic(doc, path.name)


def write_synthetic_outputs(result: Result, original_engine, dest: Path, as_of: date) -> None:
    # Called ONLY after the entire input and crosswalk have validated.
    original_engine.write_reports(result.rows, result.unmatched, dest, as_of)
    (dest / "mapping_evidence.json").write_text(json.dumps({
        "mode": "SYNTHETIC_ONLY", "real_backend_field_mapping": "UNVERIFIED",
        "cross_system_real_customer_join": "UNVERIFIED", "records": result.mapping_evidence,
        "warnings": result.warnings
    }, ensure_ascii=False, indent=2), encoding="utf-8")
