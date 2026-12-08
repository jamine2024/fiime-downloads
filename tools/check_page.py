#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面冒烟测试：三档视口渲染、筛选、搜索、抽屉、测速。

    python tools/check_page.py            # 直接 file:// 打开
    python tools/check_page.py --serve    # 起本地 http，测速阶段才有跨域许可
"""

from __future__ import annotations

import argparse
import http.server
import os
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "shots")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    os.makedirs(SHOTS, exist_ok=True)
    server = None
    if args.serve:
        handler = lambda *a, **kw: http.server.SimpleHTTPRequestHandler(  # noqa: E731
            *a, directory=ROOT, **kw
        )
        socketserver.TCPServer.allow_reuse_address = True
        server = socketserver.TCPServer(("127.0.0.1", args.port), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{args.port}/index.html"
    else:
        url = "file:///" + os.path.join(ROOT, "index.html").replace("\\", "/")

    failures: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")

        for width, height, tag in [(1440, 1100, "desk"), (1024, 1100, "tab"), (390, 900, "mob")]:
            page = browser.new_page(viewport={"width": width, "height": height})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.wait_for_timeout(700)
            page.screenshot(path=os.path.join(SHOTS, f"{tag}.png"), full_page=True)

            cards = page.locator(".app-card:visible").count()
            hscroll = page.evaluate(
                "document.documentElement.scrollWidth > document.documentElement.clientWidth"
            )
            broken = page.evaluate(
                "Array.from(document.images).filter(i=>!i.complete||i.naturalWidth===0).length"
            )
            print(f"{tag:<4} cards={cards} hscroll={hscroll} brokenImg={broken} errors={errors}")
            if cards != 8:
                failures.append(f"{tag}: 卡片数 {cards} ≠ 8")
            if hscroll:
                failures.append(f"{tag}: 出现横向滚动")
            if broken:
                failures.append(f"{tag}: {broken} 张图未加载")
            if errors:
                failures.append(f"{tag}: JS 异常 {errors}")
            page.close()

        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto(url)
        page.wait_for_timeout(400)

        page.click('.chip[data-cat="voice"]')
        voice = page.locator(".app-card:visible").count()
        print("筛选「声音与配音」 ->", voice)
        if voice != 2:
            failures.append(f"voice 筛选 {voice} ≠ 2")

        page.fill("#q", "配音")
        print("筛选 + 搜索「配音」 ->", page.locator(".app-card:visible").count())

        page.click('.chip[data-cat="all"]')
        page.fill("#q", "zzz")
        empty_on = page.locator("#empty.is-on").count()
        print("无结果空态 ->", empty_on)
        if empty_on != 1:
            failures.append("空态未显示")

        page.fill("#q", "")
        contact = (page.inner_text("#manta-voice .download-btn")).replace("\n", " | ")
        print("配音助手按钮 ->", contact)
        if "联系客服获取" not in contact:
            failures.append("配音助手未显示联系客服")

        page.locator("#okb .download-btn").click()
        page.wait_for_timeout(2600)
        print("抽屉打开 ->", page.locator("#drawer.is-on").count())
        print("线路状态 ->", page.inner_text("#dl-status-text"))
        print("线路条数 ->", page.locator(".mirror-row").count())
        print("SHA-256  ->", (page.inner_text("#meta-sha"))[:16] + "…")
        page.screenshot(path=os.path.join(SHOTS, "drawer.png"))
        page.close()
        browser.close()

    if server:
        server.shutdown()

    if failures:
        print("\n失败：", file=sys.stderr)
        for f in failures:
            print("  - " + f, file=sys.stderr)
        return 1
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
