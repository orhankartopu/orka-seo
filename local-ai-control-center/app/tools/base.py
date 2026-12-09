"""Arac temel tipleri ve merkezi kayit (Tool Registry).

Yeni arac eklemek icin bir Tool olusturup registry.register(tool) cagirmak yeterli;
ana ajan kodu degismez.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    category: str
    run: Callable[[str], str]
    input_hint: str = ""


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Arac zaten kayitli: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def has(self, name: str) -> bool:
        return name in self._tools

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def catalog_text(self) -> str:
        """Modele sunulacak arac listesi."""
        lines = []
        for t in self._tools.values():
            hint = f" (girdi: {t.input_hint})" if t.input_hint else ""
            lines.append(f"- {t.name}: {t.description}{hint}")
        return "\n".join(lines)

    def as_dicts(self) -> list[dict]:
        return [
            {"name": t.name, "description": t.description,
             "category": t.category, "input_hint": t.input_hint}
            for t in self._tools.values()
        ]
