"""Adapter factory."""
from __future__ import annotations

from .. import systems
from .base import Adapter
from .cordys import CordysAdapter
from .fnos import FnosAdapter
from .otobo import OtoboAdapter
from .wikijs import WikiAdapter

_REGISTRY = {
    "otobo": OtoboAdapter,
    "cordys": CordysAdapter,
    "wikijs": WikiAdapter,
    "fnos": FnosAdapter,
}


def build(system: str) -> Adapter:
    cls = _REGISTRY.get(system)
    if not cls:
        raise KeyError("unknown_system")
    return cls(systems.system(system))


def names() -> list[str]:
    return sorted(_REGISTRY)
