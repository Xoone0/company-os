"""Locate configuration in both layouts: workspace `plugin/` and installed plugin."""
from __future__ import annotations

from pathlib import Path


def config_file(name: str) -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "config" / name
        if candidate.exists():
            return candidate
    # fall back to <plugin-root>/config/<name> (created at install time)
    return here.parents[1] / "config" / name
