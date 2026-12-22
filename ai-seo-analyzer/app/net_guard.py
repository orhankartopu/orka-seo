"""SSRF koruması — kullanıcı/dış kaynaklı URL'lerin yerel/özel ağ kaynaklarına erişmesini engeller.

Phase 23 güvenlik denetimi (F1): crawler ve diğer dış-URL getiricileri; loopback (127.0.0.1),
özel ağ (RFC1918), link-local (169.254.x — bulut metadata dahil), reserved, multicast ve
unspecified adreslere erişmemeli. Aksi halde bir public sayfa 127.0.0.1:8100'e yönlendirip
(loopback tam güvenilir olduğundan) ayrıcalıklı uçlara ulaşabilir.

İki katman:
- `assert_url_safe`: şema/port/host biçimi + DNS'in TÜM sonuçları (istek öncesi, her redirect adımında).
- `safe_client` / `safe_async_client`: bağlantı ANINDA host yeniden çözülür, denetlenir ve soket
  yalnız denetlenen IP'ye açılır (DNS-rebinding TOCTOU kapalı). TLS SNI ve Host başlığı asıl adla kalır.
  Bu istemciler ortam proxy değişkenlerini KULLANMAZ (proxy DNS'i kendisi çözerdi).
- `safe_get` / `asafe_get`: redirect, gövde boyutu ve toplam süre sınırları.

Yalnız DIŞ URL'ler içindir; Ollama ve kardeş servis gibi yapılandırılmış yerel çağrılar bunu kullanmaz.
Yerel/geliştirme testi için SEO_ALLOW_PRIVATE_FETCH=1 ile açık opt-in bypass (varsayılan KAPALI);
bypass açıkken bile bulut metadata / link-local adresleri engellenir.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import time
from urllib.parse import urlparse

import anyio
import httpcore
import httpx

ALLOWED_PORTS = frozenset({80, 443, 8080, 8443})
MAX_URL_LENGTH = 2048
MAX_REDIRECTS = 5
MAX_BYTES = 5 * 1024 * 1024
MAX_SECONDS = 30.0

_METADATA_HOSTS = frozenset({"metadata", "metadata.google.internal", "instance-data"})
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
# Bypass açıkken dahi engellenen adresler (metadata servisleri).
_ALWAYS_BLOCKED = tuple(ipaddress.ip_network(n) for n in (
    "169.254.0.0/16", "fe80::/10", "fd00:ec2::254/128", "100.100.100.200/32", "168.63.129.16/32"))
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class SSRFBlocked(ValueError):
    pass


class ResponseTooLarge(httpx.HTTPError):
    """Gövde/süre sınırı aşıldı (httpx.HTTPError alt sınıfı: mevcut hata yakalayıcılar kapsar)."""


def _allow_private() -> bool:
    return os.getenv("SEO_ALLOW_PRIVATE_FETCH", "0") in ("1", "true", "True")


def _parse_ip(ip_str: str):
    ip = ipaddress.ip_address(ip_str.split("%")[0])
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            return ip.ipv4_mapped
        if ip in _NAT64:
            return ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip


def _ip_blocked(ip_str: str) -> bool:
    try:
        ip = _parse_ip(ip_str)
    except ValueError:
        return True  # ayrıştırılamayan adres → güvenli tarafta engelle
    if any(ip in net for net in _ALWAYS_BLOCKED):
        return True
    if _allow_private():
        return False
    if ip.version == 6 and (ip.sixtofour is not None or ip.teredo is not None or ip.is_site_local):
        return True
    return (not ip.is_global or ip.is_loopback or ip.is_private or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.split("%")[0])
        return True
    except ValueError:
        return False


def resolve_checked(host: str, port: int) -> list[str]:
    """Host'u çözer; TÜM adresler güvenliyse IP listesini döner, biri bile yasaksa SSRFBlocked."""
    host = host.rstrip(".").lower()
    private_ok = _allow_private()
    if host in _METADATA_HOSTS:
        raise SSRFBlocked(f"Metadata host engellendi (SSRF): {host}")
    if _is_ip(host):
        if _ip_blocked(host):
            raise SSRFBlocked(f"Özel/loopback/metadata IP engellendi (SSRF): {host}")
        return [host]
    if not private_ok:
        if host == "localhost" or host.endswith(_LOCAL_SUFFIXES):
            raise SSRFBlocked(f"Yerel host adı engellendi (SSRF): {host}")
        try:
            socket.inet_aton(host)  # 2130706433, 0x7f.1, 0177.0.0.1, 127.1 ...
        except (OSError, ValueError):
            pass
        else:
            raise SSRFBlocked(f"Standart dışı IP yazımı engellendi (SSRF): {host}")
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError) as exc:
        raise SSRFBlocked(f"DNS çözümlenemedi: {host}") from exc
    ips = list(dict.fromkeys(info[4][0] for info in infos))
    if not ips:
        raise SSRFBlocked(f"DNS boş sonuç: {host}")
    if any(_ip_blocked(ip) for ip in ips):
        # Çözülen iç IP mesaja yazılmaz (iç ağ keşfine yaramasın).
        raise SSRFBlocked(f"Host özel/loopback/metadata adrese çözümleniyor (SSRF): {host}")
    return ips


def assert_url_safe(url: str) -> str:
    """URL güvenliyse aynen döner; değilse SSRFBlocked (ValueError) fırlatır."""
    if not url or not isinstance(url, str):
        raise SSRFBlocked("Boş/geçersiz URL.")
    if len(url) > MAX_URL_LENGTH or any(ord(c) < 32 or ord(c) == 127 for c in url):
        raise SSRFBlocked("Geçersiz URL (çok uzun veya kontrol karakteri içeriyor).")
    try:
        p = urlparse(url)
        if not p.scheme:  # şema yoksa https varsay (çıplak alan adı)
            p = urlparse("https://" + url)
        scheme = p.scheme
        host = p.hostname  # port ayrıştırma hatasını (ör. 'data:text/...') burada yakala
        port = p.port
    except ValueError as exc:
        raise SSRFBlocked("Geçersiz URL.") from exc
    if scheme not in ("http", "https"):
        raise SSRFBlocked(f"İzin verilmeyen şema: {scheme or '(yok)'}")
    if not host:
        raise SSRFBlocked("URL host içermiyor.")
    if "\\" in p.netloc or "@" in p.netloc or " " in p.netloc:
        raise SSRFBlocked("URL'de kullanıcı bilgisi veya geçersiz karakter var.")
    if port is None:
        port = 443 if scheme == "https" else 80
    if port not in ALLOWED_PORTS and not _allow_private():
        raise SSRFBlocked(f"İzin verilmeyen port: {port}")
    resolve_checked(host, port)
    return url


def is_url_safe(url: str) -> bool:
    try:
        assert_url_safe(url)
        return True
    except SSRFBlocked:
        return False


# ---------------- Bağlantı anında IP sabitleme ----------------
class _PinnedBackend(httpcore.NetworkBackend):
    def __init__(self) -> None:
        self._inner = httpcore.SyncBackend()

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            ips = resolve_checked(host, port)
        except SSRFBlocked as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        for i, ip in enumerate(ips):
            try:
                return self._inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address,
                                               socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout):
                if i == len(ips) - 1:
                    raise

    def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise httpcore.ConnectError("Unix soketi engellendi.")

    def sleep(self, seconds):
        time.sleep(seconds)


class _AsyncPinnedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self) -> None:
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            ips = await anyio.to_thread.run_sync(resolve_checked, host, port)
        except SSRFBlocked as exc:
            raise httpcore.ConnectError(str(exc)) from exc
        for i, ip in enumerate(ips):
            try:
                return await self._inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address,
                                                     socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout):
                if i == len(ips) - 1:
                    raise

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise httpcore.ConnectError("Unix soketi engellendi.")

    async def sleep(self, seconds):
        await anyio.sleep(seconds)


def safe_client(**kwargs) -> httpx.Client:
    transport = httpx.HTTPTransport()
    # httpx ağ arka ucunu parametre olarak açmıyor; test_sec_ssrf bunun etkin kaldığını doğrular.
    transport._pool._network_backend = _PinnedBackend()
    return httpx.Client(transport=transport, **kwargs)


def safe_async_client(**kwargs) -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport()
    transport._pool._network_backend = _AsyncPinnedBackend()
    return httpx.AsyncClient(transport=transport, **kwargs)


# ---------------- Sınırlı getirme ----------------
def _check_headers(r: httpx.Response, max_bytes: int) -> None:
    if "," in r.headers.get("content-encoding", ""):
        raise ResponseTooLarge("Katmanlı sıkıştırma reddedildi.")
    length = r.headers.get("content-length", "")
    if r.request.method != "HEAD" and length.isdigit() and int(length) > max_bytes:
        raise ResponseTooLarge("Yanıt boyut sınırını aşıyor.")


def _append(body: bytearray, chunk: bytes, max_bytes: int, started: float) -> None:
    body.extend(chunk)
    if len(body) > max_bytes:
        raise ResponseTooLarge("Yanıt boyut sınırını aşıyor.")
    if time.monotonic() - started > MAX_SECONDS:
        raise ResponseTooLarge("Yanıt süre sınırını aşıyor.")


def _materialize(r: httpx.Response, body: bytearray) -> httpx.Response:
    headers = [(k, v) for k, v in r.headers.multi_items()
               if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
    return httpx.Response(r.status_code, headers=headers, content=bytes(body), request=r.request)


def _next_hop(r: httpx.Response) -> str | None:
    location = r.headers.get("location")
    if not location or r.status_code not in (301, 302, 303, 307, 308):
        return None
    try:
        return str(r.url.join(location))
    except (httpx.InvalidURL, ValueError) as exc:
        raise SSRFBlocked("Geçersiz yönlendirme adresi.") from exc


def safe_get(client: httpx.Client, url: str, *, method: str = "GET", follow_redirects: bool = False,
             max_bytes: int = MAX_BYTES) -> httpx.Response:
    started = time.monotonic()
    for _ in range(MAX_REDIRECTS + 1):
        assert_url_safe(url)  # her redirect adımı yeniden denetlenir
        try:
            with client.stream(method, url, follow_redirects=False) as r:
                nxt = _next_hop(r) if follow_redirects else None
                if nxt is None:
                    _check_headers(r, max_bytes)
                    body = bytearray()
                    for chunk in r.iter_bytes():
                        _append(body, chunk, max_bytes, started)
                    return _materialize(r, body)
        except (httpx.InvalidURL, UnicodeError) as exc:
            raise SSRFBlocked("Geçersiz URL.") from exc
        url = nxt
    raise ResponseTooLarge("Yönlendirme sınırı aşıldı.")


async def asafe_get(client: httpx.AsyncClient, url: str, *, method: str = "GET",
                    follow_redirects: bool = False, max_bytes: int = MAX_BYTES) -> httpx.Response:
    started = time.monotonic()
    for _ in range(MAX_REDIRECTS + 1):
        assert_url_safe(url)
        try:
            async with client.stream(method, url, follow_redirects=False) as r:
                nxt = _next_hop(r) if follow_redirects else None
                if nxt is None:
                    _check_headers(r, max_bytes)
                    body = bytearray()
                    async for chunk in r.aiter_bytes():
                        _append(body, chunk, max_bytes, started)
                    return _materialize(r, body)
        except (httpx.InvalidURL, UnicodeError) as exc:
            raise SSRFBlocked("Geçersiz URL.") from exc
        url = nxt
    raise ResponseTooLarge("Yönlendirme sınırı aşıldı.")
