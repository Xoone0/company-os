"""Unit and golden-baseline parity tests for P05 domain maintenance_service."""
from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapters import (
    CRM_FIELD_STATUS,
    REQUIRED_OTOBO_FIELDS,
    SOURCE_READONLY_TRANSPORT,
    CordysCRMAdapter,
    CustomerPage,
    CustomerSummary,
    IncompleteCustomerListError,
    MockTransport,
    NonSyntheticSourceError,
    OfflineNetworkDisabled,
    ReadonlyTransport,
    Response,
    UnverifiedFieldError,
    build_report_from_adapter,
    build_report_from_crm,
)
from adapters.crm_adapter import SOURCE_SYNTHETIC_FIXTURE, SYNTHETIC_MARKER
from maintenance_service import (
    SOURCE_READONLY_VERIFIED,
    SOURCE_SYNTHETIC_CROSSWALK,
    Crosswalk,
    ExecutionMode,
    ExecutionModeError,
    MaintenanceContractError,
    TicketVocabularyMap,
    build_maintenance_report,
    build_maintenance_report_from_crm,
    parse_controlled_date,
    write_maintenance_outputs,
)

COMPAT_SRC = ROOT / "compatibility" / "company_maintenance_offline_compat_v0_1"
ENGINE_PATH = COMPAT_SRC.parent / "company_maintenance_followup_v0" / "followup_v0.py"
OTOBO_ADAPTER_PATH = (
    ROOT.parents[2] / "P07-after-sales-otobo" / "modules" / "otobo-adapter" / "otobo_adapter.py"
)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def load_fixture(name: str) -> dict:
    return json.loads(
        (ROOT.parents[3] / "tests" / "fixtures" / "maintenance" / name).read_text(encoding="utf-8")
    )


class MaintenanceServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compat = load_module("golden_compat", COMPAT_SRC / "compat.py")
        cls.engine = cls.compat.load_original_engine(ENGINE_PATH)
        cls.otobo_mod = load_module("p07_otobo_for_service", OTOBO_ADAPTER_PATH)
        cls.Ticket = cls.otobo_mod.Ticket
        cls.as_of = date(2026, 10, 27)
        cls.crm_doc = load_fixture("crm_customer_list.json")
        cls.otobo_doc = load_fixture("otobo_ticket_search.json")
        cls.mapping_doc = load_fixture("mapping.json")
        cls.crosswalk_doc = load_fixture("crosswalk.json")

        crm_rows = [
            {"id": x["demo_crm_key"], "name": x.get("demo_crm_label")}
            for x in cls.crm_doc["items"]
        ]
        cls.page = CordysCRMAdapter().normalize_list_response({
            "_fixture_marker": SYNTHETIC_MARKER,
            "list": crm_rows,
            "total": cls.crm_doc["total"],
            "current": 1,
            "pageSize": 6,
        })
        cls.tickets = cls.otobo_mod.OTOBOAdapter().normalize_search_response(cls.otobo_doc)
        cls.crosswalk = Crosswalk.from_synthetic_fixture(cls.crosswalk_doc)
        cls.vocab = TicketVocabularyMap.from_synthetic_mapping(cls.mapping_doc)

    def paged_crm_adapter(self, page_size: int = 2) -> CordysCRMAdapter:
        all_rows = [
            {"id": x["demo_crm_key"], "name": x.get("demo_crm_label")}
            for x in self.crm_doc["items"]
        ]

        def respond(body):
            start = (body["current"] - 1) * page_size
            return {"list": all_rows[start:start + page_size], "total": len(all_rows)}

        return CordysCRMAdapter(MockTransport({("POST", "/account/page"): respond}))

    def test_01_direct_domain_consumption_without_demo_dto_detour(self):
        page = CustomerPage(
            items=[
                CustomerSummary(id="CRM-01", name="模拟园区甲"),
                CustomerSummary(id="CRM-02", name="模拟工厂乙"),
                CustomerSummary(id="CRM-03", name="   "),
            ],
            total=3,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        tickets = [
            self.Ticket(
                ticket_id="T-100",
                customer_ref="OBO-01",
                state="open",
                priority="high",
                followup_on="2026-10-28",
                updated_at="2026-10-26",
            ),
            self.Ticket(
                ticket_id="T-200",
                customer_ref="OBO-02",
                state="closed",
                priority="low",
                followup_on=None,
                updated_at="2026-10-26",
            ),
            self.Ticket(
                ticket_id="T-ORPHAN",
                customer_ref="OBO-UNLINKED",
                state="open",
                priority="normal",
                followup_on="2026-10-29",
                updated_at="2026-10-26",
            ),
        ]
        crosswalk = Crosswalk.from_mapping(
            {"OBO-01": "CRM-01", "OBO-02": "CRM-02"},
            source=SOURCE_SYNTHETIC_CROSSWALK,
        )
        report = build_maintenance_report(page, tickets, crosswalk, self.as_of)
        self.assertEqual(report.mode, ExecutionMode.SYNTHETIC_OFFLINE)
        by_cid = {r["customer_id"]: r for r in report.rows}
        self.assertEqual(by_cid["CRM-01"]["priority"], "P1-优先联系")
        self.assertEqual(by_cid["CRM-02"]["priority"], "P3-暂不需跟进")
        self.assertEqual(by_cid["CRM-03"]["priority"], "待人工核实")
        self.assertEqual(by_cid["CRM-03"]["customer_name"], "[未提供名称]")
        self.assertEqual(
            by_cid["CRM-01"]["provenance"],
            "synthetic:CRM/CRM-01 ; synthetic:OTOBO/T-100",
        )
        self.assertEqual(len(report.unmatched), 1)
        self.assertEqual(report.unmatched[0]["ticket_id"], "T-ORPHAN")
        self.assertEqual(report.unmatched[0]["customer_ref"], "OBO-UNLINKED")
        self.assertNotIn("__UNMAPPED_SYNTHETIC_OTOBOKEY__", report.unmatched[0]["customer_ref"])
        # Evidence uses clean domain field names rather than historical demo_* keys.
        self.assertIn("otobo_customer_ref", report.mapping_evidence[0])
        self.assertIn("mapped_crm_customer_id", report.mapping_evidence[0])
        self.assertFalse(any("demo" in k for k in report.mapping_evidence[0]))

    def test_02_golden_baseline_parity_full_fixture_and_paged_crm(self):
        golden = build_report_from_adapter(
            self.page,
            self.tickets,
            self.mapping_doc,
            self.crosswalk_doc,
            self.compat,
            self.engine,
            self.as_of,
        )
        direct = build_maintenance_report(
            self.page,
            self.tickets,
            self.crosswalk,
            self.as_of,
            vocabulary=self.vocab,
        )
        from_crm = build_maintenance_report_from_crm(
            self.paged_crm_adapter(page_size=2),
            self.tickets,
            self.crosswalk,
            self.as_of,
            page_size=2,
            vocabulary=self.vocab,
        )
        golden_from_crm = build_report_from_crm(
            self.paged_crm_adapter(page_size=2),
            self.tickets,
            self.mapping_doc,
            self.crosswalk_doc,
            self.compat,
            self.engine,
            self.as_of,
            page_size=2,
        )
        self.assertEqual(direct.customers, golden.customers)
        self.assertEqual(direct.rows, golden.rows)
        self.assertEqual(from_crm.rows, golden_from_crm.rows)
        self.assertEqual(direct.warnings, golden.warnings)
        self.assertEqual(len(direct.unmatched), len(golden.unmatched))
        for d_u, g_u in zip(direct.unmatched, golden.unmatched):
            self.assertEqual(d_u["input_index"], g_u["input_index"])
            self.assertEqual(d_u["ticket_id"], g_u["ticket_id"])
            self.assertEqual(d_u["source_otobo_customer_ref"], g_u["source_otobo_customer_ref"])
            self.assertEqual(d_u["reason"], g_u["reason"])

        with tempfile.TemporaryDirectory() as tmp_service, tempfile.TemporaryDirectory() as tmp_golden:
            write_maintenance_outputs(direct, Path(tmp_service))
            self.compat.write_synthetic_outputs(golden, self.engine, Path(tmp_golden), self.as_of)
            self.assertEqual(
                (Path(tmp_service) / "followup_list.csv").read_bytes(),
                (Path(tmp_golden) / "followup_list.csv").read_bytes(),
            )

    def test_03_golden_baseline_parity_across_all_edge_cases(self):
        one_page = CordysCRMAdapter().normalize_list_response({
            "_fixture_marker": SYNTHETIC_MARKER,
            "list": [{"id": "CRM-E1", "name": "   "}],
            "total": 1,
        })
        cw_doc = {
            "_fixture_marker": SYNTHETIC_MARKER,
            "rule_evidence": "EXPLICIT_SYNTHETIC_CROSSWALK_ONLY",
            "pairs": [
                {
                    "crm_demo_id": "CRM-E1",
                    "otobo_demo_ref": "OBO-E1",
                    "source_note": "fictional_explicit_link",
                }
            ],
        }
        cw = Crosswalk.from_synthetic_fixture(cw_doc)

        scenarios = [
            # Empty crosswalk
            ([], copy.deepcopy({**cw_doc, "pairs": []})),
            # Conflicting versions of same ticket
            (
                [
                    self.Ticket("T-CONF", "OBO-E1", "fake_work_open", "fake_level_normal", "2026-10-29", "2026-10-26"),
                    self.Ticket("T-CONF", "OBO-E1", "fake_work_closed", "fake_level_normal", None, "2026-10-26"),
                ],
                cw_doc,
            ),
            # Exact 14-day boundary -> P2
            (
                [self.Ticket("T-14D", "OBO-E1", "fake_work_open", "fake_level_normal", "2026-10-29", "2026-10-13")],
                cw_doc,
            ),
            # 15-day stale -> manual review
            (
                [self.Ticket("T-15D", "OBO-E1", "fake_work_open", "fake_level_normal", "2026-10-29", "2026-10-12")],
                cw_doc,
            ),
            # Future updated_at -> manual review
            (
                [self.Ticket("T-FUT", "OBO-E1", "fake_work_open", "fake_level_normal", "2026-10-29", "2026-10-28")],
                cw_doc,
            ),
            # Due today -> P2 (not overdue)
            (
                [self.Ticket("T-TODAY", "OBO-E1", "fake_work_open", "fake_level_normal", "2026-10-27", "2026-10-26")],
                cw_doc,
            ),
            # Closed but still has followup_on -> manual review
            (
                [self.Ticket("T-CLSD", "OBO-E1", "fake_work_closed", "fake_level_low", "2026-10-30", "2026-10-26")],
                cw_doc,
            ),
            # Invalid followup_on date format -> manual review
            (
                [self.Ticket("T-BAD-DUE", "OBO-E1", "fake_work_open", "fake_level_normal", "tomorrow", "2026-10-26")],
                cw_doc,
            ),
            # Default timestamp rejection -> manual review
            (
                [self.Ticket("T-ISO", "OBO-E1", "fake_work_open", "fake_level_normal", "2026-10-29", "2026-10-26T12:00:00Z")],
                cw_doc,
            ),
        ]
        for idx, (t_list, scenario_cw_doc) in enumerate(scenarios):
            with self.subTest(scenario=idx):
                golden = build_report_from_adapter(
                    one_page,
                    t_list,
                    self.mapping_doc,
                    scenario_cw_doc,
                    self.compat,
                    self.engine,
                    self.as_of,
                )
                direct = build_maintenance_report(
                    one_page,
                    t_list,
                    Crosswalk.from_synthetic_fixture(scenario_cw_doc) if scenario_cw_doc is not cw_doc else cw,
                    self.as_of,
                    vocabulary=self.vocab,
                )
                self.assertEqual(direct.rows, golden.rows)
                self.assertEqual(direct.warnings, golden.warnings)

    def test_04_controlled_iso_timestamp_normalization_and_timezone_rules(self):
        one_page = CustomerPage(
            items=[CustomerSummary(id="CRM-1", name="模拟客户")],
            total=1,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        cw = Crosswalk.from_mapping({"OBO-1": "CRM-1"}, source=SOURCE_SYNTHETIC_CROSSWALK)

        for ts_updated, ts_due in (
            ("2026-10-26 12:00:00", "2026-10-29 09:30:00"),
            ("2026-10-26T12:00:00", "2026-10-29T09:30:00"),
            ("2026-10-26T12:00:00Z", "2026-10-29T09:30:00+08:00"),
        ):
            with self.subTest(updated=ts_updated, due=ts_due):
                tickets = [self.Ticket("T-1", "OBO-1", "open", "normal", ts_due, ts_updated)]
                off_report = build_maintenance_report(
                    one_page, tickets, cw, self.as_of, normalize_iso_timestamps=False
                )
                self.assertEqual(off_report.rows[0]["priority"], "待人工核实")

                on_report = build_maintenance_report(
                    one_page, tickets, cw, self.as_of, normalize_iso_timestamps=True
                )
                self.assertEqual(on_report.rows[0]["priority"], "P2-正常跟进")
                self.assertIn("T-1 已知跟进日期：2026-10-29", on_report.rows[0]["derived_reason"])

        tz_plus8 = timezone(timedelta(hours=8))
        # 2026-10-27T20:00:00Z is 2026-10-28 in UTC+8 -> future relative to as_of=2026-10-27!
        future_in_tz = [
            self.Ticket("T-TZ1", "OBO-1", "open", "normal", "2026-10-29T00:00:00+08:00", "2026-10-27T20:00:00Z")
        ]
        tz_report = build_maintenance_report(
            one_page,
            future_in_tz,
            cw,
            self.as_of,
            normalize_iso_timestamps=True,
            timestamp_tz=tz_plus8,
        )
        self.assertEqual(tz_report.rows[0]["priority"], "待人工核实")
        self.assertIn("位于未来", tz_report.rows[0]["review_needed"])

        # Naive timestamp when timestamp_tz is set must fail closed (None -> manual review).
        naive_ts = [
            self.Ticket("T-NAIVE", "OBO-1", "open", "normal", "2026-10-29", "2026-10-26 12:00:00")
        ]
        naive_report = build_maintenance_report(
            one_page,
            naive_ts,
            cw,
            self.as_of,
            normalize_iso_timestamps=True,
            timestamp_tz=tz_plus8,
        )
        self.assertEqual(naive_report.rows[0]["priority"], "待人工核实")
        self.assertIn("数据更新时间缺失/无效", naive_report.rows[0]["review_needed"])

        # Compact non-hyphenated dates or invalid calendar dates are always rejected.
        for invalid_date in ("20261026", "2026-02-30", "2026-02-30T12:00:00Z", "not-a-date", 123):
            self.assertIsNone(parse_controlled_date(invalid_date, normalize_iso_timestamps=True))

    def test_05_synthetic_offline_default_safety_locks(self):
        with self.assertRaises(OfflineNetworkDisabled):
            build_maintenance_report_from_crm(
                CordysCRMAdapter(), self.tickets, self.crosswalk, self.as_of
            )
        unverified_page = replace(self.page, source="unverified")
        with self.assertRaisesRegex(NonSyntheticSourceError, "unverified"):
            build_maintenance_report(unverified_page, self.tickets, self.crosswalk, self.as_of)

        ro_page = replace(self.page, source=SOURCE_READONLY_TRANSPORT)
        with self.assertRaisesRegex(NonSyntheticSourceError, SOURCE_READONLY_TRANSPORT):
            build_maintenance_report(ro_page, self.tickets, self.crosswalk, self.as_of)

        unverified_cw = Crosswalk.from_mapping({"OBO-FAKE-A": "CRM-FAKE-01"})
        with self.assertRaisesRegex(NonSyntheticSourceError, "unverified"):
            build_maintenance_report(self.page, self.tickets, unverified_cw, self.as_of)

        ro_transport = ReadonlyTransport(lambda *a, **kw: Response(200, {"list": [], "total": 0}))
        with self.assertRaisesRegex(NonSyntheticSourceError, "non-offline"):
            build_maintenance_report(
                self.page, self.tickets, self.crosswalk, self.as_of, transport=ro_transport
            )
        with self.assertRaisesRegex(NonSyntheticSourceError, "non-offline"):
            build_maintenance_report_from_crm(
                CordysCRMAdapter(ro_transport), self.tickets, self.crosswalk, self.as_of
            )

    def test_06_readonly_verified_mode_fails_closed_unless_all_gates_pass(self):
        ro_transport = ReadonlyTransport(
            lambda *a, **kw: Response(200, {"list": [{"id": "CRM-RO-01", "name": "脱敏企业"}], "total": 1})
        )
        ro_adapter = CordysCRMAdapter(ro_transport)
        ro_page = ro_adapter.list_all_customers()
        ro_cw = Crosswalk.from_mapping({"OBO-RO-01": "CRM-RO-01"}, source=SOURCE_READONLY_VERIFIED)
        ro_tickets = [self.Ticket("OTO-RO-1", "OBO-RO-01", "open", "high", "2026-10-28", "2026-10-26")]

        # Gate 1: Default repo OTOBO & crosswalk status are UNVERIFIED -> fail closed on BOTH entrypoints
        # and BEFORE issuing any transport request in build_maintenance_report_from_crm!
        fresh_ro = ReadonlyTransport(
            lambda *a, **kw: Response(200, {"list": [{"id": "CRM-RO-01"}], "total": 1})
        )
        with self.assertRaises(UnverifiedFieldError):
            build_maintenance_report_from_crm(
                CordysCRMAdapter(fresh_ro),
                ro_tickets,
                ro_cw,
                self.as_of,
                mode=ExecutionMode.READONLY_VERIFIED,
            )
        self.assertEqual(len(fresh_ro.calls), 0)
        with self.assertRaises(UnverifiedFieldError):
            build_maintenance_report(
                ro_page,
                ro_tickets,
                ro_cw,
                self.as_of,
                mode=ExecutionMode.READONLY_VERIFIED,
                transport=ro_transport,
            )

        verified_otobo = {f: "VERIFIED_SCHEMA" for f in REQUIRED_OTOBO_FIELDS}
        # Gate 1b: Partial verification (missing crosswalk verification) -> fail closed!
        with self.assertRaisesRegex(UnverifiedFieldError, r"crosswalk\.customer_link"):
            build_maintenance_report(
                ro_page,
                ro_tickets,
                ro_cw,
                self.as_of,
                mode=ExecutionMode.READONLY_VERIFIED,
                transport=ro_transport,
                otobo_field_status=verified_otobo,
            )

        # Gate 2: Verified schema fields, but missing/offline/mock transport -> fail closed!
        for bad_transport in (None, MockTransport({})):
            with self.assertRaisesRegex(ExecutionModeError, "ReadonlyTransport"):
                build_maintenance_report(
                    ro_page,
                    ro_tickets,
                    ro_cw,
                    self.as_of,
                    mode=ExecutionMode.READONLY_VERIFIED,
                    transport=bad_transport,
                    otobo_field_status=verified_otobo,
                    cross_system_status="VERIFIED_SCHEMA",
                )
        with self.assertRaisesRegex(ExecutionModeError, "ReadonlyTransport"):
            build_maintenance_report_from_crm(
                self.paged_crm_adapter(),
                ro_tickets,
                ro_cw,
                self.as_of,
                mode=ExecutionMode.READONLY_VERIFIED,
                otobo_field_status=verified_otobo,
                cross_system_status="VERIFIED_SCHEMA",
            )

        # Gate 3: Synthetic CustomerPage or synthetic Crosswalk rejected in READONLY_VERIFIED!
        with self.assertRaisesRegex(ExecutionModeError, "CustomerPage source"):
            build_maintenance_report(
                replace(ro_page, source=SOURCE_SYNTHETIC_FIXTURE),
                ro_tickets,
                ro_cw,
                self.as_of,
                mode=ExecutionMode.READONLY_VERIFIED,
                transport=ro_transport,
                otobo_field_status=verified_otobo,
                cross_system_status="VERIFIED_SCHEMA",
            )
        with self.assertRaisesRegex(ExecutionModeError, "Crosswalk source"):
            build_maintenance_report(
                ro_page,
                ro_tickets,
                Crosswalk.from_mapping({"OBO-RO-01": "CRM-RO-01"}, source=SOURCE_SYNTHETIC_CROSSWALK),
                self.as_of,
                mode=ExecutionMode.READONLY_VERIFIED,
                transport=ro_transport,
                otobo_field_status=verified_otobo,
                cross_system_status="VERIFIED_SCHEMA",
            )

    def test_07_readonly_verified_switches_to_desensitized_provenance(self):
        ro_transport = ReadonlyTransport(
            lambda *a, **kw: Response(
                200,
                {
                    "list": [
                        {"id": "CRM-RO-01", "name": "脱敏客户敏感名称不应进入溯源列"},
                        {"id": "CRM-RO-02", "name": None},
                    ],
                    "total": 2,
                },
            )
        )
        ro_adapter = CordysCRMAdapter(ro_transport)
        ro_cw = Crosswalk.from_pairs(
            [{"crm_customer_id": "CRM-RO-01", "otobo_customer_ref": "OBO-RO-01"}],
            source=SOURCE_READONLY_VERIFIED,
        )
        ro_tickets = [
            self.Ticket("OTO-RO-101", "OBO-RO-01", "open", "high", "2026-10-28", "2026-10-26"),
            self.Ticket("OTO-RO-ORPHAN", "OBO-RO-UNLINKED", "open", "normal", None, "2026-10-26"),
        ]
        verified_otobo = {f: "VERIFIED_SCHEMA" for f in REQUIRED_OTOBO_FIELDS}

        report = build_maintenance_report_from_crm(
            ro_adapter,
            ro_tickets,
            ro_cw,
            self.as_of,
            mode=ExecutionMode.READONLY_VERIFIED,
            crm_field_status=CRM_FIELD_STATUS,
            otobo_field_status=verified_otobo,
            cross_system_status="VERIFIED_SCHEMA",
        )
        self.assertEqual(report.mode, ExecutionMode.READONLY_VERIFIED)
        by_cid = {r["customer_id"]: r for r in report.rows}
        self.assertEqual(
            by_cid["CRM-RO-01"]["provenance"],
            "readonly_verified:CRM/CRM-RO-01 ; readonly_verified:OTOBO/OTO-RO-101",
        )
        self.assertEqual(
            by_cid["CRM-RO-02"]["provenance"],
            "readonly_verified:CRM/CRM-RO-02 ; readonly_verified:OTOBO/none",
        )
        for row in report.rows:
            self.assertNotIn("synthetic:", row["provenance"])
            self.assertNotIn("脱敏客户敏感名称", row["provenance"])
        self.assertEqual(report.mapping_evidence[0]["source"], "readonly_verified:OTOBO/OTO-RO-101")
        self.assertEqual(report.mapping_evidence[0]["crosswalk_evidence"], "explicit_verified")
        self.assertEqual(report.unmatched[0]["reason"], "显式对应表没有确认该工单客户关系；不可推断客户归属")

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            write_maintenance_outputs(report, out_dir)
            md = (out_dir / "followup_list.md").read_text(encoding="utf-8")
            audit = json.loads((out_dir / "mapping_evidence.json").read_text(encoding="utf-8"))
            self.assertIn("受控只读已核验模式", md)
            self.assertNotIn("合成数据，仅内部演示", md)
            self.assertEqual(audit["mode"], "READONLY_VERIFIED")
            self.assertEqual(audit["real_backend_field_mapping"], "VERIFIED_SCHEMA")
            self.assertEqual(audit["cross_system_real_customer_join"], "VERIFIED_SCHEMA")

    def test_08_domain_contract_validation_failures(self):
        with self.assertRaises(TypeError):
            build_maintenance_report({}, [], self.crosswalk, self.as_of)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            build_maintenance_report(self.page, [], {}, self.as_of)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            build_maintenance_report(
                self.page, [], self.crosswalk, datetime(2026, 10, 27, 12, 0)  # type: ignore[arg-type]
            )
        with self.assertRaises(TypeError):
            build_maintenance_report(self.page, "not-a-seq", self.crosswalk, self.as_of)  # type: ignore[arg-type]
        with self.assertRaises(ExecutionModeError):
            build_maintenance_report(
                self.page, [], self.crosswalk, self.as_of, mode="BAD"  # type: ignore[arg-type]
            )

        # Incomplete CustomerPage
        with self.assertRaises(IncompleteCustomerListError):
            build_maintenance_report(
                replace(self.page, total=99), self.tickets, self.crosswalk, self.as_of
            )

        # Duplicate customer ID on direct CustomerPage
        dup_page = CustomerPage(
            items=[CustomerSummary(id="C1"), CustomerSummary(id="C1")],
            total=2,
            source=SOURCE_SYNTHETIC_FIXTURE,
        )
        with self.assertRaisesRegex(MaintenanceContractError, "duplicate customer ID"):
            build_maintenance_report(
                dup_page,
                [],
                Crosswalk.from_mapping({}, source=SOURCE_SYNTHETIC_CROSSWALK),
                self.as_of,
            )

        # Crosswalk pointing to missing CRM customer
        bad_cw = Crosswalk.from_mapping(
            {"OBO-X": "CRM-NOT-EXIST"}, source=SOURCE_SYNTHETIC_CROSSWALK
        )
        with self.assertRaisesRegex(MaintenanceContractError, "CRM customer 'CRM-NOT-EXIST' missing"):
            build_maintenance_report(self.page, [], bad_cw, self.as_of)

        # Duplicate OTOBO ref in Crosswalk.from_pairs
        with self.assertRaisesRegex(MaintenanceContractError, "duplicate/ambiguous"):
            Crosswalk.from_pairs([
                {"crm_customer_id": "CRM-1", "otobo_customer_ref": "OBO-DUP"},
                {"crm_customer_id": "CRM-2", "otobo_customer_ref": "OBO-DUP"},
            ])

        # Same ticket_id pointing to conflicting customer_ref
        conflicting_owner_tickets = [
            self.Ticket("OTO-SAME", "OBO-FAKE-A", "open", "normal", None, "2026-10-26"),
            self.Ticket("OTO-SAME", "OBO-FAKE-B", "open", "normal", None, "2026-10-26"),
        ]
        with self.assertRaisesRegex(MaintenanceContractError, "conflicting customer owner"):
            build_maintenance_report(self.page, conflicting_owner_tickets, self.crosswalk, self.as_of)

        # Non-Ticket dict or non-string optional field
        with self.assertRaisesRegex(TypeError, "ticket row 0"):
            build_maintenance_report(self.page, [{"ticket_id": "T1"}], self.crosswalk, self.as_of)
        with self.assertRaisesRegex(MaintenanceContractError, "ticket_id missing/invalid"):
            build_maintenance_report(
                self.page, [SimpleNamespace(ticket_id="  ", customer_ref=None, state=None,
                                            priority=None, followup_on=None, updated_at=None)],
                self.crosswalk, self.as_of,
            )
        with self.assertRaisesRegex(MaintenanceContractError, "string or null"):
            build_maintenance_report(
                self.page, [self.Ticket("OTO-BAD", customer_ref=999)],  # type: ignore[arg-type]
                self.crosswalk, self.as_of,
            )

        # Invalid target state/priority or bad table in TicketVocabularyMap
        with self.assertRaisesRegex(MaintenanceContractError, "invalid target state or priority"):
            TicketVocabularyMap(state_map={"x": "invalid_state"}, priority_map={})
        with self.assertRaisesRegex(MaintenanceContractError, "invalid target state or priority"):
            TicketVocabularyMap(state_map={}, priority_map={"x": "urgent_invalid"})
        with self.assertRaises(MaintenanceContractError):
            TicketVocabularyMap(state_map={"": "open"}, priority_map={})
        with self.assertRaises(MaintenanceContractError):
            TicketVocabularyMap(state_map=[], priority_map={})  # type: ignore[arg-type]
        for bad_map_doc in (
            {},
            {"_fixture_marker": SYNTHETIC_MARKER, "mapping_evidence": "WRONG"},
            {"_fixture_marker": SYNTHETIC_MARKER, "mapping_evidence": "SYNTHETIC_TEST_FIELDS_ONLY"},
        ):
            with self.assertRaises(MaintenanceContractError):
                TicketVocabularyMap.from_synthetic_mapping(bad_map_doc)

    def test_09_crosswalk_and_from_crm_boundary_guards(self):
        with self.assertRaises(TypeError):
            build_maintenance_report_from_crm("not-adapter", [], self.crosswalk, self.as_of)  # type: ignore[arg-type]
        with self.assertRaises(ExecutionModeError):
            build_maintenance_report_from_crm(
                self.paged_crm_adapter(), [], self.crosswalk, self.as_of, mode="BAD"  # type: ignore[arg-type]
            )
        with self.assertRaises(TypeError):
            build_maintenance_report(
                CustomerPage(items=["not-summary"], total=1, source=SOURCE_SYNTHETIC_FIXTURE),  # type: ignore[list-item]
                [],
                Crosswalk.from_mapping({}, source=SOURCE_SYNTHETIC_CROSSWALK),
                self.as_of,
            )
        with self.assertRaises(MaintenanceContractError):
            build_maintenance_report(
                CustomerPage(items=[CustomerSummary(id="  ")], total=1, source=SOURCE_SYNTHETIC_FIXTURE),
                [],
                Crosswalk.from_mapping({}, source=SOURCE_SYNTHETIC_CROSSWALK),
                self.as_of,
            )
        with self.assertRaises(MaintenanceContractError):
            build_maintenance_report(
                CustomerPage(items=[CustomerSummary(id="C1", name=123)], total=1, source=SOURCE_SYNTHETIC_FIXTURE),  # type: ignore[arg-type]
                [],
                Crosswalk.from_mapping({}, source=SOURCE_SYNTHETIC_CROSSWALK),
                self.as_of,
            )
        with self.assertRaises(TypeError):
            build_maintenance_report(self.page, [], self.crosswalk, self.as_of, vocabulary="bad")  # type: ignore[arg-type]

        for bad_cw_args in (
            ([], "synthetic_crosswalk"),
            ({}, "   "),
            ({"   ": "CRM-1"}, "synthetic_crosswalk"),
            ({"OBO-1": "   "}, "synthetic_crosswalk"),
            ({"OBO-1": "CRM-1", " OBO-1 ": "CRM-1"}, "synthetic_crosswalk"),
        ):
            with self.assertRaises(MaintenanceContractError):
                Crosswalk(otobo_to_crm=bad_cw_args[0], source=bad_cw_args[1])  # type: ignore[arg-type]

        for bad_cw_doc in (
            {},
            {"_fixture_marker": SYNTHETIC_MARKER, "error": "boom"},
            {"_fixture_marker": SYNTHETIC_MARKER, "rule_evidence": "WRONG", "pairs": []},
            {"_fixture_marker": SYNTHETIC_MARKER, "rule_evidence": "EXPLICIT_SYNTHETIC_CROSSWALK_ONLY", "pairs": "bad"},
            {
                "_fixture_marker": SYNTHETIC_MARKER,
                "rule_evidence": "EXPLICIT_SYNTHETIC_CROSSWALK_ONLY",
                "pairs": [{"crm_demo_id": "CRM-1", "otobo_demo_ref": "OBO-1", "source_note": "wrong"}],
            },
        ):
            with self.assertRaises(MaintenanceContractError):
                Crosswalk.from_synthetic_fixture(bad_cw_doc)

        # Export with empty unmatched list writes "无"
        clean_report = build_maintenance_report(
            CustomerPage(items=[CustomerSummary(id="C1", name="甲")], total=1, source=SOURCE_SYNTHETIC_FIXTURE),
            [self.Ticket("T1", "OBO-1", "closed", "low", None, "2026-10-26")],
            Crosswalk.from_mapping({"OBO-1": "C1"}, source=SOURCE_SYNTHETIC_CROSSWALK),
            self.as_of,
        )
        with tempfile.TemporaryDirectory() as tmp:
            write_maintenance_outputs(clean_report, Path(tmp))
            md = (Path(tmp) / "followup_list.md").read_text(encoding="utf-8")
            self.assertIn("## 未匹配工单（不自动猜测客户关系）\n\n无", md)


if __name__ == "__main__":
    unittest.main()
