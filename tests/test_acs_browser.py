"""ACS Publications(pubs.acs.org)隧道下载流程(假页面, 不触网)。"""

import base64

from openpaper import acs_browser as ab

ARTICLE = "https://pubs.acs.org/doi/10.1021/acs.inorgchem.3c02981"
PDF_URL = "https://pubs.acs.org/inocaj/article-pdf/63/1/184/1764168/ic3c02981.pdf"
PDF = b"%PDF-1.4" + b"x" * 6000
HTML = "<html><head><title>Antimony Bromide</title></head><body>Buy This Article</body></html>"


class _Page:
    """states 依次是每次轮询的页面状态(空串=挑战页/跳转中); 耗尽后一直是最后一项。"""

    def __init__(self, states, pdf=PDF, html=HTML):
        self._states = iter(states)
        self._last = states[-1] if states else ""
        self._pdf, self._html = pdf, html
        self.frames, self.fetched, self.closed = [], None, False

    def goto(self, url, **kw):
        self.url = url

    def evaluate(self, js, arg=None):
        if js == ab.STATE_JS:
            self._last = next(self._states, self._last)
            return self._last
        if js == ab.PDF_URL_JS:
            return PDF_URL if self._last else None  # 文章页才有这个 meta
        self.fetched = arg[0]
        return {"status": 200, "b64": base64.b64encode(self._pdf).decode()}

    def content(self):
        return self._html

    def wait_for_timeout(self, ms):
        pass

    def close(self):
        self.closed = True


class _Context:
    def __init__(self, page):
        self.page = page

    def new_page(self):
        return self.page


def test_download_fetches_pdf_linked_by_article_page():
    page = _Page(["", "", "ok"])
    result = ab.download(_Context(page), ARTICLE, wait_s=5, poll_s=0)
    assert PDF == result.pdf
    assert not result.guest
    assert PDF_URL == page.fetched  # 用页面自己的 PDF 链接, 不必拼 DOI
    assert page.closed


def test_download_reports_guest_without_requesting_pdf():
    page = _Page(["", "guest"])
    result = ab.download(_Context(page), ARTICLE, wait_s=5, poll_s=0)
    assert (None, True, HTML) == (result.pdf, result.guest, result.html)
    assert None is page.fetched  # 无机构权限时请求 PDF 只会被重定向回摘要页
    assert page.closed


def test_download_gives_up_when_article_never_loads():
    page = _Page([""], pdf=b"")
    result = ab.download(_Context(page), ARTICLE, wait_s=0)
    assert (None, False) == (result.pdf, result.guest)
    assert None is page.fetched
    assert page.closed


def test_download_rejects_html_answer():
    page = _Page(["ok"], pdf=b"<!doctype html><title>Access Options</title>")
    result = ab.download(_Context(page), ARTICLE, wait_s=5, poll_s=0)
    assert (None, False) == (result.pdf, result.guest)
