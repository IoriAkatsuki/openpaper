"""RSC / Taylor & Francis 适配器回归测试: 标题不重复、header 内标题/作者可读取。"""

import pytest

from openpaper.extractors.publisher_adapters import rsc, tandfonline

RSC_HTML = """
<html><head></head><body>
<header><h1 class="headline">Header Title</h1>
<div class="article__authors"><a>Alice Smith</a><a>Bob Jones</a></div></header>
<div id="article-body">
  <section><h2>Introduction</h2><p>Intro paragraph text.</p></section>
  <section><h2>Results</h2><p>Findings paragraph text.</p></section>
</div>
</body></html>
"""

TF_HTML = """
<html><head></head><body>
<header><h1 class="article-header__title">Header Title</h1>
<span class="author-name">Alice Smith</span><span class="author-name">Bob Jones</span></header>
<div class="article-body">
  <section><h2>Introduction</h2><p>Intro paragraph text.</p></section>
  <section><h2>Results</h2><p>Findings paragraph text.</p></section>
</div>
</body></html>
"""


@pytest.mark.parametrize(("adapter", "html", "url"), [
    (rsc, RSC_HTML, "https://pubs.rsc.org/en/content/articlehtml/2024/sc/d4sc00001a"),
    (tandfonline, TF_HTML, "https://www.tandfonline.com/doi/full/10.1080/x"),
])
def test_no_duplicate_headings_and_header_metadata(adapter, html, url):
    out = adapter.extract(html, url)
    text = out["full_text"]
    assert 1 == text.count("Introduction")
    assert 1 == text.count("Results")
    assert "## Introduction\n\nIntro paragraph text." in text
    assert "Header Title" == out["title"]
    assert ["Alice Smith", "Bob Jones"] == out["authors"]


@pytest.mark.parametrize("adapter", [rsc, tandfonline])
def test_meta_tags_still_used(adapter):
    html = ('<html><head><meta name="citation_title" content="Meta Title">'
            '<meta name="citation_author" content="Carol"></head>'
            '<body><header>x</header></body></html>')
    out = adapter.extract(html, "")
    assert "Meta Title" == out["title"]
    assert ["Carol"] == out["authors"]
