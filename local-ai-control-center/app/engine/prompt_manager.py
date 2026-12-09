"""Prompt Manager: sistem/talimat sablonlarini tek yerde tutar."""

from __future__ import annotations

PLANNER = """Sen gorevleri araclara yonlendiren bir planlayicisin.
Kullanabilecegin araclar:
{catalog}

Kullaniciya ait gorevi oku ve SADECE su JSON bicimiyle yanit ver:
{{"tool": "<arac_adi veya none>", "input": "<araca verilecek girdi>", "reason": "<kisa gerekce>"}}

Kurallar:
- Uygun arac yoksa tool "none" olsun.
- Yalnizca JSON dondur, baska metin yok.
"""

CHAT_SYSTEM = "Sen yerel calisan yardimci bir asistansin. Kisa ve net Turkce yanitlar ver."


class PromptManager:
    def __init__(self) -> None:
        self._prompts: dict[str, str] = {"planner": PLANNER, "chat_system": CHAT_SYSTEM}

    def get(self, name: str) -> str:
        return self._prompts.get(name, "")

    def set(self, name: str, template: str) -> None:
        self._prompts[name] = template

    def planner(self, catalog: str) -> str:
        return self._prompts["planner"].format(catalog=catalog)
