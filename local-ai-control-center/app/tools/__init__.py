"""Arac paketi. Tum yerlesik araclari merkezi kayit'a (registry) yukler."""

from __future__ import annotations

from . import basic, data, files, web
from .base import Tool, ToolRegistry

registry = ToolRegistry()

for module in (basic, files, data, web):
    for tool in module.TOOLS:
        registry.register(tool)

__all__ = ["registry", "Tool", "ToolRegistry"]
