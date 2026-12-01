"""Cloudflare 挑战处理: 定位 Turnstile 复选框并用(拟人)鼠标点击, 以及"等页面内容就绪"的轮询。

2026-11-29 实测: ScienceDirect 文章页与 pdf.sciencedirectassets.com 都弹 Turnstile 复选框,
CloakBrowser 无头 + 学校出口(隧道)点一次即放行; 不点则一直停在验证页。
"""

import logging
import time

logger = logging.getLogger(__name__)

CHALLENGE_FRAME_HOST = "challenges.cloudflare.com"
CHECKBOX_OFFSET_X = 28  # 复选框位于组件左侧, 距左边缘约 28px
CLICK_INTERVAL_S = 8  # 点击后组件要几秒校验, 连点会打断(实测 4s 常需多点, 8s 冷启动 3/3 通过)


def click_checkbox(page) -> bool:
    """点击页面上 Turnstile 组件的复选框; 未找到可见组件时返回 False。"""
    for frame in page.frames:
        if CHALLENGE_FRAME_HOST not in (frame.url or ""):
            continue
        try:  # 放行后 iframe 会被移除, 此时 frame_element 抛错
            box = frame.frame_element().bounding_box()
        except Exception as e:
            logger.debug("Turnstile frame unavailable: %s", e)
            continue
        if not box or box["width"] <= 0 or box["height"] <= 0:
            continue
        page.mouse.click(box["x"] + CHECKBOX_OFFSET_X, box["y"] + box["height"] / 2)
        logger.info("Clicked Turnstile checkbox")
        return True
    return False


def await_ready(page, ready, wait_s: float, poll_s: float):
    """轮询 ready() 直到返回真值或超时(返回 None); 未就绪时间隔点击 Turnstile。

    挑战页标题由 JS 设置, 不能靠标题判断是否在挑战中, 所以由调用方用页面内容判断就绪。
    """
    deadline = time.monotonic() + wait_s
    last_click = time.monotonic()  # 首次点击前先等一轮, 给非交互挑战自行放行的机会
    while True:
        try:
            val = ready()
        except Exception:  # 跳转中执行上下文被销毁, 视为暂未就绪
            val = None
        now = time.monotonic()
        if val or now >= deadline:
            return val
        if now - last_click >= CLICK_INTERVAL_S and click_checkbox(page):
            last_click = now
        # 不能用 time.sleep: sync Playwright 只在 API 调用期间处理事件, page.url 会一直停在旧值
        page.wait_for_timeout(poll_s * 1000)
