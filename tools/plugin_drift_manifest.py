"""Desensitized source-drift manifest for local plugin trees (Phase 2 / Hermes source convergence).

Compares two directory trees of Python sources (for example the FNOS workspace copy of
`companyos-integration` and the copy currently loaded by Hermes) WITHOUT emitting any
source text, string literal, comment, absolute path or secret. Output is JSON containing only:

- relative POSIX paths, SHA-256, byte size and line count per `.py` file;
- whether the whole-module AST is equal (formatting/comment-only drift vs semantic drift);
- imported module names;
- per top-level symbol (functions, classes and `Class.method`) an AST hash, plus a
  `<module>` hash covering non-definition top-level statements (e.g. tool registration
  tables, constants and decorators applied at import time).

Standard library only, offline, read-only. Files whose names look like secrets or
environment configuration are listed by relative path only and never read.

Usage:
    python3 -B tools/plugin_drift_manifest.py --left DIR --right DIR \
        [--left-label workspace] [--right-label loaded]
    python3 -B tools/plugin_drift_manifest.py --single DIR
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

MANIFEST_VERSION = "plugin-drift-manifest/v1"
MODULE_SYMBOL = "<module>"
EXCLUDED_DIRS = frozenset({"__pycache__", ".git", ".hg", ".svn", ".venv", "venv", "node_modules", ".mypy_cache"})
_SENSITIVE_NAME_RE = re.compile(
    r"(secret|credential|passw|token|private[_-]?key|\.env|_env(?:\.py)?$|^env(?:\.py)?$)",
    re.I,
)


def _has_sensitive_part(rel_path: Path) -> bool:
    return any(_SENSITIVE_NAME_RE.search(part) for part in rel_path.parts)


def _has_excluded_dir(rel_path: Path) -> bool:
    return any(part in EXCLUDED_DIRS for part in rel_path.parts[:-1])


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ast_hash(node: ast.AST) -> str:
    return _sha256_hex(ast.dump(node, annotate_fields=True, include_attributes=False).encode("utf-8"))


def _imports(tree: ast.Module) -> list[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    return sorted(mods)


def _symbols(tree: ast.Module) -> dict[str, str]:
    symbols: dict[str, str] = {}
    module_rest: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols[node.name] = _ast_hash(node)
        elif isinstance(node, ast.ClassDef):
            symbols[node.name] = _ast_hash(node)
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols[f"{node.name}.{sub.name}"] = _ast_hash(sub)
        else:
            module_rest.append(node)
    symbols[MODULE_SYMBOL] = _ast_hash(ast.Module(body=module_rest, type_ignores=[]))
    return dict(sorted(symbols.items()))


def describe_file(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    info: dict[str, Any] = {
        "sha256": _sha256_hex(data),
        "size": len(data),
        "lines": data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1),
    }
    try:
        tree = ast.parse(data, filename="<redacted>")
    except (SyntaxError, ValueError):
        info.update(parse_error=True, module_ast_sha256=None, imports=[], symbols={})
        return info
    info.update(
        parse_error=False,
        module_ast_sha256=_ast_hash(tree),
        imports=_imports(tree),
        symbols=_symbols(tree),
    )
    return info


_DISALLOWED_ANCESTOR_DIRS = frozenset({"__pycache__", ".git", ".hg", ".svn", ".mypy_cache"})


def _is_disallowed_root(path: Path) -> bool:
    return (
        _has_sensitive_part(path)
        or path.name in EXCLUDED_DIRS
        or any(part in _DISALLOWED_ANCESTOR_DIRS for part in path.parts[:-1])
    )


def build_manifest(root: Path) -> dict[str, Any]:
    root = Path(root)
    try:
        resolved_root = root.resolve()
    except (RuntimeError, OSError) as exc:
        raise ValueError("manifest root could not be resolved safely") from exc
    if _is_disallowed_root(root) or _is_disallowed_root(resolved_root):
        raise ValueError("manifest root or its resolved target is a sensitive or excluded directory")
    if not resolved_root.is_dir():
        raise NotADirectoryError("manifest root must be an existing directory")
    files: dict[str, Any] = {}
    skipped_sensitive: list[str] = []
    skipped_outside: list[str] = []
    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            dpath = Path(dirpath) / d
            drel_path = dpath.relative_to(resolved_root)
            drel = drel_path.as_posix()
            if d in EXCLUDED_DIRS:
                continue
            if _has_sensitive_part(drel_path):
                skipped_sensitive.append(drel)
                continue
            if dpath.is_symlink():
                try:
                    resolved_drel = dpath.resolve().relative_to(resolved_root)
                except (ValueError, RuntimeError, OSError):
                    skipped_outside.append(drel)
                    continue
                if _has_sensitive_part(resolved_drel):
                    skipped_sensitive.append(drel)
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for name in sorted(filenames):
            full = Path(dirpath) / name
            rel_path = full.relative_to(resolved_root)
            rel = rel_path.as_posix()
            if _has_sensitive_part(rel_path):
                skipped_sensitive.append(rel)
                continue
            if not name.endswith(".py"):
                continue
            try:
                resolved_full = full.resolve()
                resolved_rel = resolved_full.relative_to(resolved_root)
            except (ValueError, RuntimeError, OSError):
                skipped_outside.append(rel)
                continue
            if _has_sensitive_part(resolved_rel):
                skipped_sensitive.append(rel)
                continue
            if _has_excluded_dir(resolved_rel):
                continue
            if full.is_symlink() and not resolved_full.name.endswith(".py"):
                skipped_sensitive.append(rel)
                continue
            if not resolved_full.is_file():
                continue
            files[rel] = describe_file(resolved_full)
    return {
        "manifest_version": MANIFEST_VERSION,
        "file_count": len(files),
        "files": dict(sorted(files.items())),
        "skipped_sensitive": sorted(skipped_sensitive),
        "skipped_outside_root": sorted(skipped_outside),
    }


def compare_manifests(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    lf, rf = left["files"], right["files"]
    identical: list[str] = []
    differing: dict[str, Any] = {}
    for rel in sorted(set(lf) & set(rf)):
        a, b = lf[rel], rf[rel]
        if a["sha256"] == b["sha256"]:
            identical.append(rel)
            continue
        sa, sb = a["symbols"], b["symbols"]
        changed = sorted(k for k in set(sa) & set(sb) if sa[k] != sb[k])
        differing[rel] = {
            "ast_equal": (
                not a["parse_error"] and not b["parse_error"]
                and a["module_ast_sha256"] == b["module_ast_sha256"]
            ),
            "parse_error": [a["parse_error"], b["parse_error"]],
            "changed_symbols": changed,
            "module_level_changed": MODULE_SYMBOL in changed,
            "only_left_symbols": sorted(set(sa) - set(sb)),
            "only_right_symbols": sorted(set(sb) - set(sa)),
            "imports_only_left": sorted(set(a["imports"]) - set(b["imports"])),
            "imports_only_right": sorted(set(b["imports"]) - set(a["imports"])),
            "lines": [a["lines"], b["lines"]],
        }
    return {
        "common_count": len(set(lf) & set(rf)),
        "identical_count": len(identical),
        "differing_count": len(differing),
        "identical": identical,
        "differing": differing,
        "only_left": sorted(set(lf) - set(rf)),
        "only_right": sorted(set(rf) - set(lf)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--single", type=Path)
    group.add_argument("--left", type=Path)
    parser.add_argument("--right", type=Path)
    parser.add_argument("--left-label", default="left")
    parser.add_argument("--right-label", default="right")
    args = parser.parse_args(argv)
    if args.single is not None:
        out: dict[str, Any] = {"mode": "single", "manifest": build_manifest(args.single)}
    else:
        if args.right is None:
            parser.error("--left requires --right")
        left = build_manifest(args.left)
        right = build_manifest(args.right)
        out = {
            "mode": "compare",
            "labels": [args.left_label, args.right_label],
            "comparison": compare_manifests(left, right),
            "left": left,
            "right": right,
        }
    json.dump(out, sys.stdout, ensure_ascii=True, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
