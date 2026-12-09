"""SSRF koruması — kullanıcı/dış kaynaklı URL'lerin yerel/özel ağ kaynaklarına erişmesini engeller.

Phase 23 güvenlik denetimi (F1): crawler ve diğer dış-URL getiricileri; loopback (127.0.0.1),
özel ağ (RFC1918), link-local (169.254.x — bulut metadata dahil), reserved, multicast ve
unspecified adreslere erişmemeli. Aksi halde bir public sayfa 127.0.0.1:8100'e yönlendirip
(loopback tam güvenilir olduğundan) ayrıcalıklı uçlara ulaşabilir.

- Yalnız http/https şemasına izin verilir.
- Host bir IP ise doğrudan; değilse DNS çözülür ve TÜM çözülen adresler kontrol edilir
  (temel DNS-rebinding savunması; bağlanma anındaki yeniden-çözümleme için TOCTOU kalıntısı
  dürüstçe bilinir — bkz. docs/security).
- IPv4-mapped IPv6 açılır.
- Yerel/geliştirme testi için SEO_ALLOW_PRIVATE_FETCH=1 ile açık opt-in bypass (varsayılan KAPALI).
"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse


class SSRFBlocked(ValueError):
    pass


def _allow_private() -> bool:
    return os.getenv("SEO_ALLOW_PRIVATE_FETCH", "0") in ("1", "true", "True")


def _ip_blocked(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True  # ayrıştırılamayan adres → güvenli tarafta engelle
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified)


def assert_url_safe(url: str) -> str:
    """URL güvenliyse normalize edip döner; değilse SSRFBlocked (ValueError) fırlatır."""
    if not url or not isinstance(url, str):
        raise SSRFBlocked("Boş/geçersiz URL.")
    try:
        p = urlparse(url)
        if not p.scheme:  # şema yoksa https varsay (çıplak alan adı)
            p = urlparse("https://" + url)
        scheme = p.scheme
        host = p.hostname  # port ayrıştırma hatasını (ör. 'data:text/...') burada yakala
    except ValueError as exc:
        raise SSRFBlocked(f"Geçersiz URL: {exc}")
    if scheme not in ("http", "https"):
        raise SSRFBlocked(f"İzin verilmeyen şema: {scheme or '(yok)'}")
    if not host:
        raise SSRFBlocked("URL host içermiyor.")
    if _allow_private():
        return url
    # 1) host bir IP literali mi (IPv6 köşeli parantez dahil)
    try:
        ipaddress.ip_address(host)
        if _ip_blocked(host):
            raise SSRFBlocked(f"Özel/loopback/metadata IP engellendi (SSRF): {host}")
        return url
    except ValueError:
        pass  # IP değil → DNS çöz
    # 2) DNS — tüm çözülen adresleri kontrol et (rebinding'e karşı temel savunma)
    port = p.port or (443 if p.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError) as exc:
        raise SSRFBlocked(f"DNS çözümlenemedi: {host} ({exc})")
    if not infos:
        raise SSRFBlocked(f"DNS boş sonuç: {host}")
    for info in infos:
        sockaddr = info[4]
        if _ip_blocked(sockaddr[0]):
            raise SSRFBlocked(f"Host özel/loopback/metadata adrese çözümleniyor (SSRF): {host} → {sockaddr[0]}")
    return url


def is_url_safe(url: str) -> bool:
    try:
        assert_url_safe(url)
        return True
    except SSRFBlocked:
        return False
