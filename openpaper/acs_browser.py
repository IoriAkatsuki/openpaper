"""ACS Publications(pubs.acs.org) 经隧道的无头浏览器下载 PDF。

2026-12-01 实测(南邮):
- 首次访问弹 Cloudflare 挑战, 多数 10-15s 自动通过, 偶尔要点 Turnstile;
- 文章页引用的第三方资源(Google Fonts 等)从学校出口连不上, 等不到 domcontentloaded/networkidle,
  只能按页面内容判断就绪;
- ACS 不认当前出口的机构权限时(文章页显示 Buy This Article), PDF 请求被 302 回摘要页,
  换别的路径再请求也拿不到, 应直接回报原因;
- 页面脚本会请求隧道连不上的主机, Chrome 随即在后台反复重连(关页面也停不下来)。所以本流程只开
  一个页面、不依赖 load 事件、尽快结束, 抓取后由 fetcher 关掉浏览器。
"""

import base64
import logging
from dataclasses import dataclass

from .carsi_browser import FETCH_JS
from .turnstile import await_ready

logger = logging.getLogger(__name__)

NAV_TIMEOUT_MS = 60_000
FETCH_TIMEOUT_MS = 120_000
STEP_WAIT_S = 60  # 含过 Cloudflare 挑战的时间
POLL_S = 2
MIN_PDF_BYTES = 5000
NOT_ENTITLED_REASON = ("ACS 没有给当前网络出口机构全文权限(文章页显示 Buy This Article): "
                       "学校未订阅该刊, 或 ACS 临时限制了该 IP 的访问。可稍后重试。")

STATE_JS = """() => {
  if (!/(^|\\.)pubs\\.acs\\.org$/.test(location.hostname)) return '';
  if (!document.querySelector('meta[name="citation_pdf_url"]')) return '';  // 挑战页/跳转中
  return /Buy This Article/.test(document.body ? document.body.textContent : '') ? 'guest' : 'ok';
}"""
PDF_URL_JS = """() => ((document.querySelector('meta[name="citation_pdf_url"]') || {}).content || null)"""


@dataclass
class AcsResult:
    pdf: bytes | None = None
    guest: bool = False  # ACS 未给当前会话机构权限
    html: str = ""  # 摘要页 HTML(guest 时用于提取元数据)


def _goto(page, url: str) -> None:
    try:  # 只等导航提交: 文章页的 domcontentloaded 会被连不上的第三方资源拖住
        page.goto(url, wait_until="commit", timeout=NAV_TIMEOUT_MS)
    except Exception as e:
        logger.info("ACS navigation: %s", str(e)[:120])


def _pdf_bytes(res) -> bytes | None:
    body = base64.b64decode(res.get("b64") or "") if isinstance(res, dict) else b""
    if body[:5] != b"%PDF-" or len(body) < MIN_PDF_BYTES:
        logger.info("ACS: response is not a PDF (%d bytes)", len(body))
        return None
    return body


def download(ctx, article_url: str, wait_s: float = STEP_WAIT_S, poll_s: float = POLL_S) -> AcsResult:
    """打开文章页(过挑战)后页内 fetch 页面给出的 PDF 链接。"""
    page = ctx.new_page()
    try:
        _goto(page, article_url)
        state = await_ready(page, lambda: page.evaluate(STATE_JS), wait_s, poll_s)
        if state == "guest":
            return AcsResult(guest=True, html=page.content())
        pdf_url = page.evaluate(PDF_URL_JS)
        res = page.evaluate(FETCH_JS, [pdf_url, FETCH_TIMEOUT_MS]) if pdf_url else {}
    finally:
        page.close()
    return AcsResult(pdf=_pdf_bytes(res))
