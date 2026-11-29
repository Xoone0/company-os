"""Repository-wide offline architecture, contract, golden-baseline, and single-line guardrails."""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]

FROZEN_GOLDEN_SHA256 = {
    "projects/P05-company-business-os/modules/cordyscrm-integration/compatibility/company_maintenance_followup_v0/followup_v0.py": (
        "7fe363156fe227a382bc1a617097d38ed70a0f19d4495a02348756e4f44281cd"
    ),
    "projects/P05-company-business-os/modules/cordyscrm-integration/compatibility/company_maintenance_offline_compat_v0_1/compat.py": (
        "180bc2fc525ddfd4dc7125ef7fc5263c1b43a634dfecc0a1a56f9096a2f6a2bc"
    ),
}

FORBIDDEN_NETWORK_MODULES = frozenset({
    "socket",
    "ssl",
    "http.client",
    "urllib.request",
    "urllib3",
    "requests",
    "httpx",
    "aiohttp",
    "ftplib",
    "smtplib",
    "imaplib",
    "poplib",
})

ALLOWED_COMPANY_PROJECTS = frozenset({
    "P05-company-business-os",
    "P07-after-sales-otobo",
    "P08-company-content-operations",
})

_FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
_PRIVATE_IPV4_RE = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
)
_SECRET_TOKEN_RE = re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,})\b")


def _parse_contract_references(yaml_text: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in yaml_text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line or line == "contracts:":
            continue
        stripped = line.lstrip()
        if stripped.startswith("- "):
            if current is not None:
                entries.append(current)
            current = {}
            stripped = stripped[2:].strip()
        if current is not None and ":" in stripped:
            k, v = stripped.split(":", 1)
            current[k.strip()] = v.strip()
    if current is not None:
        entries.append(current)
    return entries


class RepoGuardrailTests(unittest.TestCase):
    def test_01_all_markdown_relative_links_resolve(self):
        broken: list[tuple[str, str]] = []
        for md in sorted(ROOT.rglob("*.md")):
            if any(part.startswith(".git") or part.startswith(".test-sandbox-") for part in md.parts):
                continue
            cleaned = _FENCED_CODE_RE.sub("", md.read_text(encoding="utf-8"))
            for match in _MD_LINK_RE.finditer(cleaned):
                target = match.group(1).strip()
                if "://" in target or target.startswith("#") or target.startswith("mailto:"):
                    continue
                rel = target.split("#", 1)[0]
                if not rel:
                    continue
                if not (md.parent / rel).resolve().exists():
                    broken.append((str(md.relative_to(ROOT)), target))
        self.assertEqual(broken, [], f"Broken relative Markdown links: {broken}")

    def test_02_contract_references_yaml_integrity_and_disabled_gate(self):
        yaml_path = ROOT / "CONTRACT_REFERENCES.yaml"
        entries = _parse_contract_references(yaml_path.read_text(encoding="utf-8"))
        by_id = {e["contract_id"]: e for e in entries if "contract_id" in e}
        for cid in ("C-TICKET-001", "C-HANDOVER-001", "C-DELIVERY-001", "C-DELIVERABLE-001"):
            self.assertIn(cid, by_id)
            entry = by_id[cid]
            self.assertEqual(entry.get("repository"), "company-os")
            contract_file = ROOT / entry.get("contract_path", "")
            self.assertTrue(
                contract_file.is_file(),
                f"{cid} contract_path {entry.get('contract_path')!r} does not exist",
            )
        for entry in entries:
            if entry.get("evidence_status") != "VERIFIED_SCHEMA":
                self.assertEqual(
                    entry.get("enabled"),
                    "false",
                    f"Unverified contract {entry.get('contract_id')} must keep enabled: false",
                )

    def test_03_frozen_compatibility_golden_baseline_checksums(self):
        for rel_path, expected_sha in FROZEN_GOLDEN_SHA256.items():
            actual_sha = hashlib.sha256((ROOT / rel_path).read_bytes()).hexdigest()
            self.assertEqual(
                actual_sha,
                expected_sha,
                f"Frozen golden baseline {rel_path} was modified!",
            )

    def test_04_ast_zero_network_imports_and_company_single_line_isolation(self):
        project_dirs = {
            p.name for p in (ROOT / "projects").iterdir() if p.is_dir() and not p.name.startswith(".")
        }
        self.assertEqual(
            project_dirs,
            ALLOWED_COMPANY_PROJECTS,
            f"Unexpected non-Company project directory detected: {project_dirs}",
        )

        violations: list[tuple[str, str]] = []
        for py_file in sorted((ROOT / "projects").rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in FORBIDDEN_NETWORK_MODULES or alias.name.split(".")[0] in FORBIDDEN_NETWORK_MODULES:
                            violations.append((str(py_file.relative_to(ROOT)), alias.name))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    mod = node.module
                    if mod in FORBIDDEN_NETWORK_MODULES or mod.split(".")[0] in FORBIDDEN_NETWORK_MODULES:
                        violations.append((str(py_file.relative_to(ROOT)), mod))
        self.assertEqual(violations, [], f"Forbidden network module imports found: {violations}")

        this_file = (ROOT / "tests" / "test_repo_guardrails.py").resolve()
        for path in sorted(ROOT.rglob("*")):
            if (
                not path.is_file()
                or path.resolve() == this_file
                or any(part.startswith(".git") or part.startswith(".test-sandbox-") or part == "__pycache__" for part in path.parts)
            ):
                continue
            if path.suffix in {".py", ".md", ".json", ".yaml", ".yml"}:
                content = path.read_text(encoding="utf-8")
                self.assertIsNone(
                    _PRIVATE_IPV4_RE.search(content),
                    f"Private IPv4 literal found in {path.relative_to(ROOT)}",
                )
                self.assertIsNone(
                    _SECRET_TOKEN_RE.search(content),
                    f"Secret token pattern found in {path.relative_to(ROOT)}",
                )


if __name__ == "__main__":
    unittest.main()
