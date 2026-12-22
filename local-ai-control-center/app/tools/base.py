"""Arac temel tipleri ve merkezi kayit (Tool Registry).

Yeni arac eklemek icin bir Tool olusturup registry.register(tool) cagirmak yeterli;
ana ajan kodu degismez.

Izin seviyesi (level): read < write < destructive. Seviye kodda tanimlidir, calisma
aninda (model, girdi ya da API ile) degistirilemez. Seviye belirtilmeyen arac
"destructive" sayilir ve insan onayi olmadan calismaz.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .. import agent_audit
from ..redact import redact

LEVELS = {"read": 0, "write": 1, "destructive": 2}
MAX_INPUT = 200_000   # karakter
MAX_OUTPUT = 40_000   # karakter


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    category: str
    run: Callable[[str], str]
    input_hint: str = ""
    level: str = "destructive"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Arac zaten kayitli: {tool.name}")
        if tool.level not in LEVELS:
            raise ValueError(f"Gecersiz izin seviyesi: {tool.level}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def has(self, name: str) -> bool:
        return name in self._tools

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def execute(self, name: str, raw: str, *, actor: str, max_level: str = "write",
                approved: bool = False) -> str:
        """Tek calistirma kapisi: allowlist + seviye + onay + sir maskeleme + denetim."""
        tool = self._tools.get(name)
        denied = None
        if tool is None:
            denied = "Arac allowlist'te yok."
        elif tool.level == "destructive" and not approved:
            denied = "Yikici islem insan onayi gerektirir."
        elif not approved and LEVELS[tool.level] > LEVELS[max_level]:
            denied = f"Bu baglamda '{tool.level}' seviyesinde arac calistirilamaz."
        elif len(raw) > MAX_INPUT:
            denied = "Arac girdisi cok buyuk."
        if denied:
            agent_audit.record("tool_denied", tool=name, actor=actor, reason=denied)
            raise PermissionError(denied)
        try:
            result = redact(tool.run(raw))[:MAX_OUTPUT]
        except Exception as exc:
            agent_audit.record("tool_error", tool=name, actor=actor, level=tool.level,
                               error=type(exc).__name__)
            raise
        agent_audit.record("tool_run", tool=name, actor=actor, level=tool.level,
                           input_chars=len(raw), output_chars=len(result))
        return result

    def catalog_text(self, max_level: str = "write") -> str:
        """Modele sunulacak arac listesi (yalniz izinli seviyeler)."""
        lines = []
        for t in self._tools.values():
            if LEVELS[t.level] > LEVELS[max_level]:
                continue
            hint = f" (girdi: {t.input_hint})" if t.input_hint else ""
            lines.append(f"- {t.name}: {t.description}{hint}")
        return "\n".join(lines)

    def as_dicts(self) -> list[dict]:
        return [
            {"name": t.name, "description": t.description,
             "category": t.category, "input_hint": t.input_hint, "level": t.level}
            for t in self._tools.values()
        ]
