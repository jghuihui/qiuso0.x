#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QIUOS 桌面渲染验证：跳过 OOBE，走真实登录流程进入桌面并截图。"""
import json
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8777/index.html"
OUT = "/tmp/qiuos-desktop-final.png"

# 仅跳过首次设置，保留真实锁屏->登录流程
PRESET = {
    "fluentos.oobe_completed": "true",
    "fluentos.assets_cached": "true",
}


def main():
    injection = (
        "(function(){var d=" + json.dumps(PRESET) + ";"
        "for(var k in d){try{localStorage.setItem(k,d[k])}catch(e){}}})();"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        ctx = browser.new_context(viewport={"width": 1366, "height": 768})
        ctx.add_init_script(script=injection)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))
        page.goto(URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)

        # 点击锁屏进入登录界面
        page.mouse.click(683, 384)
        page.wait_for_timeout(1200)

        # 输入默认 PIN 登录
        pin = page.locator("#login-pin")
        if pin.count():
            pin.fill("1234")
            pin.press("Enter")
            page.wait_for_timeout(3500)
            print("已执行 PIN 登录")
        else:
            print("未找到 PIN 输入框，当前可能已在桌面")

        page.screenshot(path=OUT, full_page=False)
        print(f"截图已保存: {OUT}")

        # 收集桌面图标文字
        icon_labels = page.locator(".desktop-icon-label, [class*='icon-label']").all_text_contents()
        print(f"桌面图标标签: {[t.strip() for t in icon_labels if t.strip()][:20]}")

        # 检查第三方应用关键词
        body_text = page.locator("body").inner_text()
        third_kw = ["bilibili", "淘宝", "ChatGPT", "抖音", "支付宝", "京东", "微博"]
        found = [k for k in third_kw if k in body_text]
        print(f"可见第三方应用关键词: {found if found else '无'}")

        print("=== JS 错误 ===")
        for e in errors[:10]:
            print(e)
        if not errors:
            print("无 JS 错误")
        browser.close()


if __name__ == "__main__":
    main()
