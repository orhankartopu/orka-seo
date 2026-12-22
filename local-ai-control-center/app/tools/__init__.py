"""Arac paketi. Tum yerlesik araclari merkezi kayit'a (registry) yukler."""

from __future__ import annotations

from dataclasses import replace

from . import basic, data, files, web
from .base import Tool, ToolRegistry

registry = ToolRegistry()

# Dosya araclarinin izin seviyeleri. Burada olmayan ve seviyesiz tanimlanan arac "destructive" kalir.
_FILE_LEVELS = {"read_file": "read", "read_json": "read", "read_csv": "read", "create_file": "write"}

for module in (basic, files, data, web):
    for tool in module.TOOLS:
        if tool.name in _FILE_LEVELS:
            tool = replace(tool, level=_FILE_LEVELS[tool.name])
        registry.register(tool)

__all__ = ["registry", "Tool", "ToolRegistry"]
