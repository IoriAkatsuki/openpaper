"""fetcher 在隧道启用/健康与否时的路由(不触网)。"""

import pytest

from openpaper import fetcher as fm
from openpaper.config import Config
from openpaper.models import Paper

DOI = "10.1002/adma.202311515"
URL = "https://onlinelibrary.wiley.com/doi/10.1002/adma.202311515"


class _ReachedWebVPN(Exception):
    pass


def _fetcher(tmp_path, monkeypatch, healthy, enabled=True):
    cfg = Config(school="南京邮电大学", tunnel_enabled=enabled, output_dir=str(tmp_path / "p"),
                 cache_dir=str(tmp_path / "c"), cookie_path=str(tmp_path / "k.json"),
                 chrome_profile_dir=str(tmp_path / "cp"), carsi_cookie_dir=str(tmp_path / "cc"),
                 carsi_profile_dir=str(tmp_path / "cpp"))
    f = fm.PaperFetcher(cfg, interactive=False)
    f._tunnel_health._check = lambda p: healthy
    monkeypatch.setattr(f, "_try_open_access", lambda doi: None)
    monkeypatch.setattr(f, "_resolve_doi", lambda doi: URL)
    return f


def test_healthy_tunnel_takes_tunnel_path(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    seen = {}
    monkeypatch.setattr(f, "_fetch_via_tunnel", lambda d, u, p: seen.update(d=d, u=u) or p)
    monkeypatch.setattr(f, "_try_publisher_pdf", lambda *a: pytest.fail("WebVPN path used"))
    f.fetch(DOI, use_cache=False)
    assert {"d": DOI, "u": URL} == seen
    assert "socks5h://127.0.0.1:1088" == f._cf._proxy
    assert URL == f._gateway_url(URL)


@pytest.mark.parametrize("healthy,enabled", [(False, True), (True, False)])
def test_unhealthy_or_disabled_keeps_webvpn_path(tmp_path, monkeypatch, healthy, enabled):
    f = _fetcher(tmp_path, monkeypatch, healthy=healthy, enabled=enabled)
    monkeypatch.setattr(f, "_fetch_via_tunnel", lambda *a: pytest.fail("tunnel path used"))

    def webvpn(*a):
        raise _ReachedWebVPN  # 到达原 WebVPN 路径即停止, 不再触网

    monkeypatch.setattr(f, "_try_publisher_pdf", webvpn)
    with pytest.raises(_ReachedWebVPN):
        f.fetch(DOI, use_cache=False)
    assert "" == f._cf._proxy


def test_tunnel_path_order_and_metadata_reason(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    f._route_proxy = "socks5h://127.0.0.1:1088"
    order = []
    monkeypatch.setattr(f, "_tunnel_browser_pdf", lambda *a: order.append("browser"))
    monkeypatch.setattr(f, "_tunnel_requests_pdf", lambda *a: order.append("requests"))
    monkeypatch.setattr(f, "_tunnel_html", lambda u, p: order.append("html") or p)
    paper = f._fetch_via_tunnel(DOI, URL, Paper(doi=DOI))
    assert ["browser", "requests", "html"] == order
    assert "metadata_only" == paper.status
    assert "隧道" in paper.status_reason


def test_tunnel_browser_success_short_circuits(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    got = Paper(doi=DOI, full_text="x" * fm.MIN_FULLTEXT_LEN, source="tunnel_browser")
    monkeypatch.setattr(f, "_tunnel_browser_pdf", lambda *a: got)
    monkeypatch.setattr(f, "_tunnel_requests_pdf", lambda *a: pytest.fail("not needed"))
    paper = f._fetch_via_tunnel(DOI, URL, Paper(doi=DOI))
    assert ("ok", "tunnel_browser") == (paper.status, paper.source)


def test_tunnel_failure_with_dead_tunnel_falls_back_to_webvpn(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    probes = iter([True, False])  # 路由判定时健康, 失败后复探已断
    f._tunnel_health._check = lambda p: next(probes)
    monkeypatch.setattr(f, "_fetch_via_tunnel", lambda d, u, p: Paper(doi=d, status="metadata_only"))

    def webvpn(*a):
        raise _ReachedWebVPN

    monkeypatch.setattr(f, "_try_publisher_pdf", webvpn)
    with pytest.raises(_ReachedWebVPN):
        f.fetch(DOI, use_cache=False)
    assert "" == f._route_proxy


def test_tunnel_failure_with_live_tunnel_returns_reason(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    monkeypatch.setattr(f, "_fetch_via_tunnel", lambda d, u, p: Paper(doi=d, status="metadata_only"))
    monkeypatch.setattr(f, "_try_publisher_pdf", lambda *a: pytest.fail("WebVPN path used"))
    assert "metadata_only" == f.fetch(DOI, use_cache=False).status


def test_route_switch_closes_other_browser(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    closed = []
    monkeypatch.setattr(f._tunnel_browser, "close", lambda: closed.append("tunnel"))

    class _Auth:
        browser_context = object()

        def close(self):
            closed.append("webvpn")

    f._auth = _Auth()
    f._set_route("socks5h://127.0.0.1:1088")
    f._set_route("")
    assert ["webvpn", "tunnel"] == closed


ACS_DOI = "10.1021/acs.inorgchem.3c02981"
ACS_URL = f"https://pubs.acs.org/doi/{ACS_DOI}"


def _acs_fetcher(tmp_path, monkeypatch, result):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    f._route_proxy = "socks5h://127.0.0.1:1088"
    ctx = object()
    monkeypatch.setattr(f._tunnel_browser, "context", lambda proxy: ctx)
    monkeypatch.setattr(fm, "_HAS_CLOAKBROWSER", True)
    monkeypatch.setattr(fm.acs_browser, "download", lambda c, u: result(ctx, u))
    monkeypatch.setattr(f, "_tunnel_page_fetch", lambda *a: pytest.fail("generic browser path used"))
    return f, ctx


def test_acs_uses_dedicated_browser_flow(tmp_path, monkeypatch):
    calls = {}

    def download(ctx, url):
        calls.update(ctx=ctx, url=url)
        return fm.acs_browser.AcsResult(pdf=b"%PDF-1.4x")

    def accept(doi, body, paper, source):
        calls.update(doi=doi, body=body, source=source)
        paper.source = source
        return paper

    f, ctx = _acs_fetcher(tmp_path, monkeypatch, download)
    monkeypatch.setattr(f, "_accept_pdf", accept)
    paper = f._fetch_via_tunnel(ACS_DOI, ACS_URL, Paper(doi=ACS_DOI))
    assert {"ctx": ctx, "url": ACS_URL, "doi": ACS_DOI, "body": b"%PDF-1.4x",
            "source": "tunnel_browser"} == calls
    assert "tunnel_browser" == paper.source


def test_acs_without_institutional_access_stops_further_requests(tmp_path, monkeypatch):
    html = ('<html><head><meta name="citation_title" content="Antimony Bromide"></head>'
            '<body>Buy This Article</body></html>')
    f, _ = _acs_fetcher(tmp_path, monkeypatch, lambda c, u: fm.acs_browser.AcsResult(guest=True, html=html))
    monkeypatch.setattr(f, "_tunnel_requests_pdf", lambda *a: pytest.fail("requests path used"))
    monkeypatch.setattr(f, "_tunnel_html", lambda *a: pytest.fail("html path used"))
    paper = f._fetch_via_tunnel(ACS_DOI, ACS_URL, Paper(doi=ACS_DOI))
    assert ("metadata_only", "Antimony Bromide") == (paper.status, paper.title)
    assert "ACS" in paper.status_reason


def test_acs_url_detection():
    assert True is fm.PaperFetcher._is_acs_url(ACS_URL)
    assert False is fm.PaperFetcher._is_acs_url("https://pubs.acs.org.evil.example/doi/10.1/x")
    assert False is fm.PaperFetcher._is_acs_url("https://acs.org/")


def test_fetch_closes_tunnel_browser_after_each_tunnel_fetch(tmp_path, monkeypatch):
    f = _fetcher(tmp_path, monkeypatch, healthy=True)
    monkeypatch.setattr(f, "_fetch_via_tunnel", lambda d, u, p: Paper(doi=d, status="metadata_only"))
    closed = []
    monkeypatch.setattr(f._tunnel_browser, "close", lambda: closed.append(True))
    f.fetch(DOI, use_cache=False)
    assert [True] == closed  # Chrome 的后台重连只有重启浏览器才停
