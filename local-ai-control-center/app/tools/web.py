"""Web arama araci ARAYUZU - ileride baglanmak icin stub.

Simdilik gercek ag cagrisi YAPMAZ (dis servis yok kurali). Gelecekte yerel bir
arama saglayicisi baglandiginda bu aracin govdesi doldurulacak.
"""

from __future__ import annotations

from .base import Tool


def _web_search(query: str) -> str:
    query = query.strip()
    return (
        "web_search su an bagli degil (arayuz hazir). "
        f"Istenen sorgu: '{query}'. Ileride yerel bir arama saglayicisi baglanacak."
    )


TOOLS = [
    Tool("web_search", "Web araması arayuzu (henuz bagli degil, ileride eklenecek).",
         "web", _web_search, "arama sorgusu", level="read"),
]
