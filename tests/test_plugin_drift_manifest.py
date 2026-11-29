"""Synthetic tests for tools/plugin_drift_manifest.py (PDM#01–10). No real plugin source is used."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("plugin_drift_manifest", ROOT / "tools" / "plugin_drift_manifest.py")
assert _SPEC is not None and _SPEC.loader is not None
pdm = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pdm)

CANARY = "SYNTHETIC-CANARY-LITERAL-7f3a"
SECRET_CANARY = "SYNTHETIC-SECRET-CANARY-91be"

ADAPTER_V1 = f'''"""Synthetic adapter."""
BASE = "{CANARY}"

def _call(path):
    return {{"path": path}}

class Adapter:
    def read(self, key):
        return _call(key)

    def write(self, key, value):
        return None
'''

ADAPTER_V2 = f'''"""Synthetic adapter."""
BASE = "{CANARY}"

def _call(path):
    return {{"path": path, "retry": 1}}

class Adapter:
    def read(self, key):
        return _call(key)

    def write(self, key, value):
        return None
'''

INIT_V1 = '''TOOLS = ["status", "audit_verify"]

def register(r):
    for t in TOOLS:
        r(t)
'''
INIT_COMMENT_ONLY = '''# synthetic comment-only drift
TOOLS = ["status", "audit_verify"]


def register(r):
    for t in TOOLS:  # loop
        r(t)
'''
INIT_REGISTRY_CHANGED = '''TOOLS = ["status", "audit_verify", "deliverable_register"]

def register(r):
    for t in TOOLS:
        r(t)
'''
SAME = "def ok():\n    return 1\n"


def write_tree(base: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class PluginDriftManifestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.left = self.tmp / "workspace"
        self.right = self.tmp / "loaded"
        common = {f"pkg/m{i:02d}.py": SAME for i in range(3)}
        write_tree(self.left, {**common, "pkg/adapters/cordys.py": ADAPTER_V1, "pkg/__init__.py": INIT_V1,
                               "pkg/api.py": INIT_V1})
        write_tree(self.right, {**common, "pkg/adapters/cordys.py": ADAPTER_V2,
                                "pkg/__init__.py": INIT_COMMENT_ONLY, "pkg/api.py": INIT_REGISTRY_CHANGED})

    def tearDown(self):
        self._tmp.cleanup()

    def compare(self):
        return pdm.compare_manifests(pdm.build_manifest(self.left), pdm.build_manifest(self.right))

    def test_pdm01_counts_identical_and_differing(self):
        cmp_ = self.compare()
        self.assertEqual(cmp_["common_count"], 6)
        self.assertEqual(cmp_["identical_count"], 3)
        self.assertEqual(sorted(cmp_["differing"]), ["pkg/__init__.py", "pkg/adapters/cordys.py", "pkg/api.py"])
        self.assertEqual(cmp_["only_left"], [])
        self.assertEqual(cmp_["only_right"], [])

    def test_pdm02_comment_only_drift_is_ast_equal(self):
        d = self.compare()["differing"]["pkg/__init__.py"]
        self.assertTrue(d["ast_equal"])
        self.assertEqual(d["changed_symbols"], [])
        self.assertFalse(d["module_level_changed"])

    def test_pdm03_function_body_drift_reports_symbols(self):
        d = self.compare()["differing"]["pkg/adapters/cordys.py"]
        self.assertFalse(d["ast_equal"])
        self.assertEqual(d["changed_symbols"], ["_call"])
        self.assertFalse(d["module_level_changed"])

    def test_pdm04_module_level_registration_drift_detected(self):
        d = self.compare()["differing"]["pkg/api.py"]
        self.assertFalse(d["ast_equal"])
        self.assertEqual(d["changed_symbols"], [pdm.MODULE_SYMBOL])
        self.assertTrue(d["module_level_changed"])

    def test_pdm05_output_has_no_source_literals_or_absolute_paths(self):
        write_tree(self.left, {"pkg/secrets.py": f'KEY = "{SECRET_CANARY}"\n', "pkg/.env": f"K={SECRET_CANARY}\n"})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = pdm.main(["--left", str(self.left), "--right", str(self.right),
                           "--left-label", "workspace", "--right-label", "loaded"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        data = json.loads(out)
        self.assertEqual(data["labels"], ["workspace", "loaded"])
        for needle in (CANARY, SECRET_CANARY, "retry", "audit_verify", "deliverable_register",
                       "synthetic comment", str(self.tmp), self._tmp.name):
            self.assertNotIn(needle, out)
        self.assertEqual(data["left"]["skipped_sensitive"], ["pkg/.env", "pkg/secrets.py"])
        self.assertNotIn("pkg/secrets.py", data["left"]["files"])

    def test_pdm06_syntax_error_and_only_one_side(self):
        write_tree(self.left, {"pkg/both_broken.py": "def x(:\n"})
        write_tree(self.right, {"pkg/both_broken.py": "def y(:\n", "pkg/only_right.py": "def z(:\n"})
        cmp_ = self.compare()
        self.assertEqual(cmp_["only_right"], ["pkg/only_right.py"])
        broken_diff = cmp_["differing"]["pkg/both_broken.py"]
        self.assertFalse(broken_diff["ast_equal"])
        self.assertEqual(broken_diff["parse_error"], [True, True])

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink unsupported")
    def test_pdm07_symlink_escaping_root_is_skipped_and_caches_excluded(self):
        outside = self.tmp / "outside.py"
        outside.write_text(f'X = "{CANARY}"\n', encoding="utf-8")
        try:
            os.symlink(outside, self.left / "pkg" / "link.py")
        except OSError:
            self.skipTest("cannot create symlink")
        write_tree(self.left, {"pkg/__pycache__/cached.py": SAME})
        m = pdm.build_manifest(self.left)
        self.assertEqual(m["skipped_outside_root"], ["pkg/link.py"])
        self.assertNotIn("pkg/__pycache__/cached.py", m["files"])

    def test_pdm08_single_mode_and_missing_root(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pdm.main(["--single", str(self.left)])
        data = json.loads(buf.getvalue())
        self.assertEqual(data["manifest"]["file_count"], 6)
        sym = data["manifest"]["files"]["pkg/adapters/cordys.py"]["symbols"]
        self.assertEqual(sorted(sym), [pdm.MODULE_SYMBOL, "Adapter", "Adapter.read", "Adapter.write", "_call"])
        with self.assertRaises(NotADirectoryError):
            pdm.build_manifest(self.tmp / "missing")

    def test_pdm09_sensitive_directories_are_pruned(self):
        write_tree(self.left, {
            "pkg/secrets/helper.py": f'TOKEN = "{SECRET_CANARY}"\n',
            "pkg/credentials/nested/loader.py": f'KEY = "{SECRET_CANARY}"\n',
            "pkg/env/prod.py": f'KEY = "{SECRET_CANARY}"\n',
            "pkg/.env/local.py": f'KEY = "{SECRET_CANARY}"\n',
        })
        m = pdm.build_manifest(self.left)
        self.assertEqual(m["file_count"], 6)
        for forbidden in (
            "pkg/secrets/helper.py",
            "pkg/credentials/nested/loader.py",
            "pkg/env/prod.py",
            "pkg/.env/local.py",
        ):
            self.assertNotIn(forbidden, m["files"])
        self.assertEqual(
            m["skipped_sensitive"],
            ["pkg/.env", "pkg/credentials", "pkg/env", "pkg/secrets"],
        )

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink unsupported")
    def test_pdm10_symlinks_to_sensitive_or_non_py_targets_skipped(self):
        write_tree(self.left, {
            "pkg/secrets/helper.py": f'KEY = "{SECRET_CANARY}"\n',
            "pkg/secrets.py": f'KEY = "{SECRET_CANARY}"\n',
            "pkg/.env": f"K={SECRET_CANARY}\n",
            "pkg/config.json": f'{{"k": "{SECRET_CANARY}"}}\n',
            "pkg/__pycache__/cached.py": SAME,
        })
        try:
            os.symlink(self.left / "pkg" / "secrets.py", self.left / "pkg" / "alias_file.py")
            os.symlink(self.left / "pkg" / "secrets" / "helper.py", self.left / "pkg" / "alias_dir_file.py")
            os.symlink(self.left / "pkg" / ".env", self.left / "pkg" / "alias_env.py")
            os.symlink(self.left / "pkg" / "config.json", self.left / "pkg" / "alias_cfg.py")
            os.symlink(self.left / "pkg" / "secrets", self.left / "pkg" / "alias_dir")
            os.symlink(self.left / "pkg" / "__pycache__" / "cached.py", self.left / "pkg" / "alias_cache.py")
        except OSError:
            self.skipTest("cannot create symlink")
        m = pdm.build_manifest(self.left)
        self.assertEqual(m["file_count"], 6)
        for alias in (
            "pkg/alias_file.py",
            "pkg/alias_dir_file.py",
            "pkg/alias_env.py",
            "pkg/alias_cfg.py",
            "pkg/alias_cache.py",
        ):
            self.assertNotIn(alias, m["files"])
        for expected in (
            "pkg/.env",
            "pkg/alias_cfg.py",
            "pkg/alias_dir",
            "pkg/alias_dir_file.py",
            "pkg/alias_env.py",
            "pkg/alias_file.py",
            "pkg/secrets",
            "pkg/secrets.py",
        ):
            self.assertIn(expected, m["skipped_sensitive"])
        self.assertNotIn(SECRET_CANARY, json.dumps(m))

    def test_pdm11_disallowed_root_and_symlink_targets_refused_before_scan(self):
        write_tree(self.tmp, {
            "secrets/a.py": f'K = "{SECRET_CANARY}"\n',
            "secrets/nested/b.py": f'K = "{SECRET_CANARY}"\n',
            ".env/c.py": f'K = "{SECRET_CANARY}"\n',
            ".git/hooks/d.py": SAME,
            ".venv/lib/python3.12/site-packages/companyos/mod.py": SAME,
        })
        for bad_root in (
            self.tmp / "secrets",
            self.tmp / "secrets" / "nested",
            self.tmp / ".env",
            self.tmp / ".git",
            self.tmp / ".git" / "hooks",
            self.tmp / ".venv",
        ):
            with self.subTest(bad_root=bad_root.name):
                with self.assertRaises(ValueError):
                    pdm.build_manifest(bad_root)

        # Legitimate plugin package inside a virtualenv remains scannable.
        venv_pkg = self.tmp / ".venv" / "lib" / "python3.12" / "site-packages" / "companyos"
        self.assertEqual(pdm.build_manifest(venv_pkg)["file_count"], 1)

        if hasattr(os, "symlink"):
            try:
                link_secret = self.tmp / "harmless_root"
                link_nested = self.tmp / "harmless_nested"
                link_named_secret = self.tmp / "secret_alias"
                link_harmless = self.tmp / "ok_alias"
                os.symlink(self.tmp / "secrets", link_secret)
                os.symlink(self.tmp / "secrets" / "nested", link_nested)
                os.symlink(self.left, link_named_secret)
                os.symlink(self.left, link_harmless)
            except OSError:
                self.skipTest("cannot create symlink")
            for bad_link in (link_secret, link_nested, link_named_secret):
                with self.subTest(bad_link=bad_link.name):
                    with self.assertRaises(ValueError):
                        pdm.build_manifest(bad_link)
            self.assertEqual(pdm.build_manifest(link_harmless)["file_count"], 6)


if __name__ == "__main__":
    unittest.main()
