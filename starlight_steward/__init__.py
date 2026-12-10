"""Starlight Steward — Multi-Agent Reliability & FinOps Concierge.

100% synthetic domain package for The Grand Cloudspire Observatory.
Re-exports the canonical ADK ``agent`` module lazily (PEP 562) so ``adk web .``,
``adk eval starlight_steward ...``, and ``from starlight_steward import agent``
work out of the box without causing circular imports during submodule loading.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from starlight_steward import agent as agent

__version__ = "0.1.0"
__all__ = ["__version__", "agent"]


def __getattr__(name: str) -> Any:
    if name == "agent":
        return importlib.import_module("starlight_steward.agent")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
