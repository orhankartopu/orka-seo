"""Endpoint envanterini uretir. Kullanim (servis klasorunde):
uv run python ../scripts/endpoint_inventory.py
"""
import re

from app.main import app

try:
    from app.modules import net_security as netsec
except ImportError:
    from app import net_security as netsec

PUBLIC = {("GET", "/net/status"), ("POST", "/net/pair"), ("GET", "/health"), ("GET", "/")}
BRIDGE = {"/bridge/accept", "/bridge/task"}

print(f"## {app.title}\n")
print("| Metot | URL | Sınıf | Hassasiyet | Kimlik | Ek yetki | LAN | Hata kodları |")
print("|---|---|---|---|---|---|---|---|")
for path, ops in sorted(app.openapi()["paths"].items()):
    for method in ops:
        m = method.upper()
        sample = re.sub(r"\{[^}]+\}", "x", path)
        read = m == "GET"
        if (m, path) in PUBLIC:
            row = ("A", "düşük" if path != "/net/pair" else "yüksek",
                   "yok" if path != "/net/pair" else "tek kullanımlık kod", "-", "açık", "403")
        elif path == "/net/pairing-code":
            row = ("B", "kritik", "-", "yalnız Mac", "kapalı", "401, 403")
        elif path in BRIDGE:
            row = ("D", "yüksek", "yerel anahtar / cihaz token'ı", "X-Bridge-Token", "iki anahtar", "401, 403")
        elif netsec.mac_only(m, sample, "baska-cihaz"):
            extra = "yalnız kendi cihazı" if "revoke" in path else "yalnız Mac"
            row = ("E", "kritik", "yerel anahtar / cihaz token'ı", extra, "kısıtlı", "401, 403")
        else:
            row = ("C", "orta" if read else "yüksek", "yerel anahtar / cihaz token'ı", "-", "token ile", "401, 403")
        print(f"| {m} | `{path}` | " + " | ".join(row) + " |")
