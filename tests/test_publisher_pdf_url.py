"""出版商 PDF 直链构造回归测试。"""

import pytest

from openpaper.fetcher import PaperFetcher

build = PaperFetcher._build_publisher_pdf_url
IEEE_PDF = "https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber=52187"


@pytest.mark.parametrize("resolved", [
    "https://ieeexplore.ieee.org/document/52187/",
    "https://ieeexplore.ieee.org/document/52187",
    "https://ieeexplore.ieee.org/abstract/document/52187?casa_token=x",
    "https://ieeexplore.ieee.org/stamp/stamp.jsp?tp=&arnumber=52187",
])
def test_ieee_pdf_url_from_article_url(resolved):
    assert IEEE_PDF == build("10.1109/4.52187", resolved)


def test_ieee_without_arnumber_returns_none():
    assert None is build("10.1109/4.52187", "https://ieeexplore.ieee.org/xpl/conhome")


def test_linkinghub_normalized_to_sciencedirect():
    url = "https://linkinghub.elsevier.com/retrieve/pii/S0167926025000719"
    expected = "https://www.sciencedirect.com/science/article/pii/S0167926025000719"
    assert expected == PaperFetcher._normalize_article_url(url)


def test_non_linkinghub_url_unchanged():
    url = "https://ieeexplore.ieee.org/document/52187/"
    assert url == PaperFetcher._normalize_article_url(url)


def test_browser_pdf_urls_sciencedirect_are_absolute():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1016/j.vlsi.2025.102414",
        "https://www.sciencedirect.com/science/article/pii/S0167926025000719")
    assert all(u.startswith("https://www.sciencedirect.com/science/article/pii/S0167926025000719/pdfft")
               for u in urls)
    assert 2 == len(urls)


def test_browser_pdf_urls_wiley():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1002/cta.4100", "https://onlinelibrary.wiley.com/doi/10.1002/cta.4100")
    assert [
        "https://onlinelibrary.wiley.com/doi/pdfdirect/10.1002/cta.4100",
        "https://onlinelibrary.wiley.com/doi/pdf/10.1002/cta.4100",
    ] == urls


def test_browser_pdf_urls_springer():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1007/s10836-024-06100-1",
        "https://link.springer.com/article/10.1007/s10836-024-06100-1",
    )
    assert ["https://link.springer.com/content/pdf/10.1007/s10836-024-06100-1.pdf"] == urls


@pytest.mark.parametrize("article_url", [
    "https://pubs.rsc.org/en/content/articlelanding/2024/sc/d4sc00001a",
    "https://pubs.rsc.org/en/content/articlehtml/2024/sc/d4sc00001a",
])
def test_browser_pdf_urls_rsc(article_url):
    urls = PaperFetcher._build_browser_pdf_urls("10.1039/d4sc00001a", article_url)
    assert ["https://pubs.rsc.org/en/content/articlepdf/2024/sc/d4sc00001a"] == urls
    assert "https://pubs.rsc.org/en/content/articlepdf/2024/sc/d4sc00001a" == build(
        "10.1039/d4sc00001a", article_url
    )


def test_browser_pdf_urls_rsc_non_convertible_returns_empty():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1039/d4sc00001a",
        "https://pubs.rsc.org/en/journals/journalissues/sc",
    )
    assert [] == urls


def test_browser_pdf_urls_nature():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1038/s41586-020-2649-2",
        "https://www.nature.com/articles/s41586-020-2649-2",
    )
    assert ["https://www.nature.com/articles/s41586-020-2649-2.pdf"] == urls


@pytest.mark.parametrize("article_url", [
    "https://ieeexplore.ieee.org/document/52187/",
    "https://ieeexplore.ieee.org/abstract/document/52187?casa_token=x",
    "https://ieeexplore.ieee.org/stamp/stamp.jsp?tp=&arnumber=52187",
])
def test_browser_pdf_urls_ieee(article_url):
    urls = PaperFetcher._build_browser_pdf_urls("10.1109/4.52187", article_url)
    assert [IEEE_PDF] == urls


def test_browser_pdf_urls_ieee_without_arnumber_returns_empty():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1109/4.52187",
        "https://ieeexplore.ieee.org/xpl/conhome",
    )
    assert [] == urls


def test_browser_pdf_urls_tandfonline():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1080/00207217.2024.1234567",
        "https://www.tandfonline.com/doi/full/10.1080/00207217.2024.1234567",
    )
    assert [
        "https://www.tandfonline.com/doi/pdf/10.1080/00207217.2024.1234567?needAccess=true",
        "https://www.tandfonline.com/doi/pdf/10.1080/00207217.2024.1234567",
    ] == urls


def test_browser_pdf_urls_acs():
    urls = PaperFetcher._build_browser_pdf_urls(
        "10.1021/jacs.4c00001",
        "https://pubs.acs.org/doi/10.1021/jacs.4c00001",
    )
    assert ["https://pubs.acs.org/doi/pdf/10.1021/jacs.4c00001"] == urls


@pytest.mark.parametrize(("base_url", "expected"), [
    ("https://pubs.acs.org/doi/full/10.1021/jacs.4c00001",
     "https://pubs.acs.org/doi/pdf/10.1021/jacs.4c00001"),
    ("https://pubs.acs.org/doi/abs/10.1021/jacs.4c00001",
     "https://pubs.acs.org/doi/pdf/10.1021/jacs.4c00001"),
    ("https://onlinelibrary.wiley.com/doi/full/10.1002/cta.4100",
     "https://onlinelibrary.wiley.com/doi/pdfdirect/10.1002/cta.4100"),
    ("https://www.tandfonline.com/doi/10.1080/00207217.2024.1234567",
     "https://www.tandfonline.com/doi/pdf/10.1080/00207217.2024.1234567"),
    ("https://www.tandfonline.com/doi/epdf/10.1080/00207217.2024.1234567",
     "https://www.tandfonline.com/doi/pdf/10.1080/00207217.2024.1234567"),
    ("https://pubs.rsc.org/en/content/articlehtml/2024/sc/d4sc00001a",
     "https://pubs.rsc.org/en/content/articlepdf/2024/sc/d4sc00001a"),
])
def test_find_pdf_link_strategy3_patterns(base_url, expected):
    assert expected == _bare_fetcher()._find_pdf_link("<html><body></body></html>", base_url)


def test_find_pdf_link_rsc_articlepdf_href():
    html = '<html><body><a href="/en/content/articlepdf/2024/sc/d4sc00001a">Article</a></body></html>'
    got = _bare_fetcher()._find_pdf_link(
        html, "https://pubs.rsc.org/en/content/articlelanding/2024/sc/d4sc00001a"
    )
    assert "https://pubs.rsc.org/en/content/articlepdf/2024/sc/d4sc00001a" == got


@pytest.mark.parametrize("title", ["Security Verification", "Just a moment...", "请稍候…",
                                   "Attention Required! | Cloudflare"])
def test_challenge_titles_detected(title):
    assert True is PaperFetcher._is_challenge_title(title)


@pytest.mark.parametrize("title", [
    "A novel low-hardware-cost scan chain",
    "Formal verification of hardware designs - ScienceDirect",
    "Security verification for IoT devices: a survey",
    "基于形式化验证的电路设计",
])
def test_article_title_not_challenge(title):
    assert False is PaperFetcher._is_challenge_title(title)


def _bare_fetcher(api_key=""):
    from openpaper.config import Config
    f = PaperFetcher.__new__(PaperFetcher)
    f.config = Config(elsevier_api_key=api_key)
    return f


def test_metadata_reason_suggests_elsevier_key(monkeypatch):
    monkeypatch.delenv("ELSEVIER_API_KEY", raising=False)
    reason = _bare_fetcher()._metadata_only_reason(
        "https://www.sciencedirect.com/science/article/pii/S0167926025000719")
    assert "Elsevier API key" in reason


def test_metadata_reason_generic_for_other_publishers():
    reason = _bare_fetcher()._metadata_only_reason("https://ieeexplore.ieee.org/document/1/")
    assert "Elsevier" not in reason


class _ExpiredAuth:
    needs_login = True

    def login(self, force=False):
        return False


def test_webvpn_expired_in_non_interactive_mode_reports_needs_login():
    from openpaper.models import Paper
    f = _bare_fetcher()
    f._auth = _ExpiredAuth()
    paper = f._fetch_via_webvpn("https://ieeexplore.ieee.org/document/1/", Paper(doi="10.1109/x"))
    assert "needs_login" == paper.status
    assert "openpaper login" in paper.status_reason
