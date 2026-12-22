"""SSRF / dış HTTP güvenliği. DNS ve HTTP tamamen sahte; gerçek ağa çıkılmaz."""
import asyncio
import socket

import httpx
import pytest

from app import crawler, db, net_guard
from app.config import settings
from app.modules import ai_crawler_audit, geo_content_score, sitecrawl, siteintel
from app.net_guard import SSRFBlocked, ResponseTooLarge, assert_url_safe, is_url_safe

PUBLIC = "93.184.216.34"


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    """host → IP listesi. Tanımsız host çözülemez; IP literali kendine çözülür."""
    table = {"public.test": [PUBLIC], "other.test": [PUBLIC]}

    def fake(host, port, *a, **kw):
        if host in table:
            ips = table[host]
        else:
            try:
                socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host)
            except OSError:
                raise socket.gaierror("bilinmiyor")
            ips = [host]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    monkeypatch.delenv("SEO_ALLOW_PRIVATE_FETCH", raising=False)
    return table


def mock_client(handler, cls=httpx.Client):
    return cls(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://127.1/", "http://0x7f.0.0.1/", "http://0177.0.0.1/",
    "http://2130706433/", "http://0x7f000001/", "http://127.0.0.1./", "http://localhost./",
    "http://a.localhost/", "http://nas.local/", "http://db.internal/",
    "http://metadata.google.internal/", "http://169.254.169.254/", "http://100.100.100.200/",
    "http://168.63.129.16/", "http://100.64.0.1/", "http://0.0.0.0/", "http://198.18.0.1/",
    "http://[::1]/", "http://[::]/", "http://[fe80::1]/", "http://[fc00::1]/", "http://[fec0::1]/",
    "http://[::ffff:10.0.0.1]/", "http://[::ffff:a9fe:a9fe]/", "http://[64:ff9b::7f00:1]/",
    "http://[2002:7f00:1::]/", "http://[::127.0.0.1]/",
])
def test_blocked_addresses(url):
    assert not is_url_safe(url)


@pytest.mark.parametrize("url", [
    "http://public.test:22/", "http://public.test:8000/", "http://public.test:11434/",
    "http://public.test:99999/", "http://public.test:abc/", "http://user:pw@public.test/",
    "http://public.test@127.0.0.1/", "http://127.0.0.1\\@public.test/", "http://public.test/\r\nX: 1",
    "http://[bozuk/", "http://", "://x", "file:///etc/passwd", "http://" + "a" * 3000 + ".test/",
    "http://" + "a" * 70 + ".test/", "", None, 5,
])
def test_bad_urls_raise_only_ssrfblocked(url):
    with pytest.raises(SSRFBlocked):
        assert_url_safe(url)


def test_public_allowed_and_mixed_dns_blocked(dns):
    for url in ("http://public.test/", "https://public.test:8443/x?q=1", "public.test"):
        assert assert_url_safe(url) == url
    dns["mixed.test"] = [PUBLIC, "10.0.0.1"]
    with pytest.raises(SSRFBlocked) as e:
        assert_url_safe("http://mixed.test/")
    assert "10.0.0.1" not in str(e.value)


def test_optin_still_blocks_metadata(monkeypatch):
    monkeypatch.setenv("SEO_ALLOW_PRIVATE_FETCH", "1")
    assert is_url_safe("http://127.0.0.1:8100/")
    assert not is_url_safe("http://169.254.169.254/")
    assert not is_url_safe("http://metadata.google.internal/")


class _Recorder:
    def __init__(self):
        self.calls = []

    def connect_tcp(self, host, port, **kw):
        self.calls.append((host, port))
        raise net_guard.httpcore.ConnectError("sahte")


class _AsyncRecorder(_Recorder):
    async def connect_tcp(self, host, port, **kw):
        _Recorder.connect_tcp(self, host, port)


def test_connection_is_pinned_to_checked_ip_and_rebinding_blocked(dns, monkeypatch):
    with net_guard.safe_client() as c:
        backend = c._transport._pool._network_backend
        assert isinstance(backend, net_guard._PinnedBackend)
        backend._inner = rec = _Recorder()
        with pytest.raises(httpx.ConnectError):
            c.get("http://public.test/")
        assert rec.calls == [(PUBLIC, 80)]  # ada değil, denetlenen IP'ye
        assert_url_safe("http://public.test/")  # ön denetim geçer...
        dns["public.test"] = ["127.0.0.1"]  # ...sonra DNS değişir
        with pytest.raises(httpx.ConnectError, match="SSRF"):
            c.get("http://public.test/")
        assert len(rec.calls) == 1  # soket hiç açılmadı


def test_async_connection_rebinding_blocked(dns):
    async def run():
        async with net_guard.safe_async_client() as c:
            backend = c._transport._pool._network_backend
            assert isinstance(backend, net_guard._AsyncPinnedBackend)
            backend._inner = rec = _AsyncRecorder()
            with pytest.raises(httpx.ConnectError):
                await c.get("https://public.test/")
            assert rec.calls == [(PUBLIC, 443)]
            dns["public.test"] = ["169.254.169.254"]
            with pytest.raises(httpx.ConnectError, match="SSRF"):
                await c.get("https://public.test/")
            assert len(rec.calls) == 1

    asyncio.run(run())


def redirector(target, seen):
    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "public.test":
            return httpx.Response(302, headers={"location": target})
        return httpx.Response(200, text="ic veri")
    return handler


@pytest.mark.parametrize("target", [
    "http://127.0.0.1:8000/", "//169.254.169.254/latest", "http://[::1]/", "file:///etc/passwd",
    "http://other.test:22/",
])
def test_every_redirect_hop_checked(target):
    seen = []
    with mock_client(redirector(target, seen)) as c, pytest.raises(SSRFBlocked):
        net_guard.safe_get(c, "http://public.test/", follow_redirects=True)
    assert seen == ["http://public.test/"]


def test_redirect_limit_and_allowed_redirect():
    def loop(request):
        return httpx.Response(301, headers={"location": "/again"})
    with mock_client(loop) as c, pytest.raises(ResponseTooLarge):
        net_guard.safe_get(c, "http://public.test/", follow_redirects=True)
    seen = []
    with mock_client(redirector("http://other.test/ok", seen)) as c:
        r = net_guard.safe_get(c, "http://public.test/", follow_redirects=True)
    assert r.status_code == 200 and str(r.url) == "http://other.test/ok"


def test_response_size_and_time_limits(monkeypatch):
    big = lambda req: httpx.Response(200, content=iter([b"x" * 600, b"x" * 600]))
    with mock_client(big) as c, pytest.raises(ResponseTooLarge):
        net_guard.safe_get(c, "http://public.test/", max_bytes=1000)
    stacked = lambda req: httpx.Response(200, headers={"content-encoding": "gzip, gzip"}, content=iter([b""]))
    with mock_client(stacked) as c, pytest.raises(ResponseTooLarge):
        net_guard.safe_get(c, "http://public.test/")
    monkeypatch.setattr(net_guard, "MAX_SECONDS", -1)
    with mock_client(big) as c, pytest.raises(ResponseTooLarge):
        net_guard.safe_get(c, "http://public.test/")


def fake_clients(monkeypatch, module, handler):
    if hasattr(module, "safe_client"):
        monkeypatch.setattr(module, "safe_client", lambda **kw: mock_client(handler))
    if hasattr(module, "safe_async_client"):
        monkeypatch.setattr(module, "safe_async_client",
                            lambda **kw: mock_client(handler, httpx.AsyncClient))


def test_ai_crawler_audit_and_content_score_do_not_follow_to_private(monkeypatch):
    seen = []
    handler = redirector("http://127.0.0.1:8000/robots.txt", seen)
    fake_clients(monkeypatch, ai_crawler_audit, handler)
    assert ai_crawler_audit.audit("public.test")["robots_txt"]["status"] is None
    monkeypatch.setattr(net_guard, "safe_client", lambda **kw: mock_client(handler))
    assert "guvenli degil" in geo_content_score.score_url("http://public.test/")["error"]
    assert all("127.0.0.1" not in u for u in seen)
    for bad in ("http://[x", "public.test:abc", "http://127.0.0.1/"):
        assert "error" in geo_content_score.score_url(bad)
        ai_crawler_audit.audit(bad)  # çökmez


def test_sitecrawl_refuses_private_sitemap_urls():
    def never(request):
        raise AssertionError("istek atılmamalıydı")

    async def run():
        async with mock_client(never, httpx.AsyncClient) as c:
            for url in ("http://127.0.0.1:8100/x", "ftp://public.test/", "http://[bozuk"):
                assert (await sitecrawl._crawl_one(c, url))["ok"] is False

    asyncio.run(run())


def test_sitemap_discovery_is_bounded(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "t.db")
    db.init_db()
    seen = []

    def endless(request):
        seen.append(request.url.path)
        n = len(seen)
        kids = "".join(f"<sitemap><loc>http://public.test/{n}-{i}.xml</loc></sitemap>" for i in range(20))
        return httpx.Response(200, text=f"<sitemapindex>{kids}</sitemapindex>")

    fake_clients(monkeypatch, siteintel, endless)
    asyncio.run(siteintel.discover("public.test"))
    assert len(seen) <= siteintel.MAX_SITEMAP_FETCHES + 1  # + robots.txt
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><urlset><url><loc>&a;</loc></url></urlset>'
    assert siteintel._parse_sitemap(bomb) == {"urls": [], "children": []}


def test_crawl_survives_bad_links_and_respects_robots(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(crawler, "POLITE_DELAY", 0)
    monkeypatch.delenv("SEO_IGNORE_ROBOTS", raising=False)
    db.init_db()
    seen = []

    def site(request):
        seen.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /gizli")
        links = ['http://[bozuk', 'http://public.test:abc/', 'http://127.0.0.1/', '/gizli', '/ic', '/don']
        if request.url.path == "/don":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:8100/"})
        return httpx.Response(200, headers={"content-type": "text/html"},
                              text="".join(f'<a href="{h}">x</a>' for h in links))

    fake_clients(monkeypatch, crawler, site)
    out = asyncio.run(crawler.crawl_site("http://public.test/", max_pages=5))
    assert out["robots_skipped"] >= 1 and "/gizli" not in seen
    assert crawler._active_crawls == 0


def test_concurrency_caps(monkeypatch):
    monkeypatch.setattr(crawler, "_active_crawls", crawler.MAX_CONCURRENT_CRAWLS)
    with pytest.raises(RuntimeError):
        asyncio.run(crawler.crawl_site("http://public.test/"))
    monkeypatch.setattr(sitecrawl, "_busy", lambda: True)
    assert "error" in asyncio.run(sitecrawl.start("public.test"))


def test_local_ollama_call_still_works(monkeypatch):
    """Yapılandırılmış yerel servis çağrıları SSRF korumasından etkilenmez, proxy kullanmaz."""
    from app import ollama_client
    real = httpx.AsyncClient
    seen = {}

    def factory(**kw):
        seen.update(kw)
        reply = httpx.Response(200, json={"message": {"content": "tamam"}})
        return real(transport=httpx.MockTransport(lambda r: reply))

    monkeypatch.setattr(ollama_client.httpx, "AsyncClient", factory)
    assert asyncio.run(ollama_client.summarize("x")) == "tamam"
    assert seen["trust_env"] is False
    reply_bad = lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>")))
    monkeypatch.setattr(ollama_client.httpx, "AsyncClient", reply_bad)
    with pytest.raises(ollama_client.OllamaError):
        asyncio.run(ollama_client.summarize("x"))
