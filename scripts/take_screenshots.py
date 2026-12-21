# -*- coding: utf-8 -*-
"""使用 Playwright 驱动浏览器，跑完整对话流程并截图。

运行前提：已启动 Flask 服务（python app.py），并已安装 chromium（playwright install chromium）。
用法：python scripts/take_screenshots.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5000/"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "screenshots")


def click_opt(page, name):
    page.get_by_role("button", name=name).click()
    page.wait_for_timeout(350)


def send_text(page, text):
    page.fill("#input", text)
    page.click("#sendBtn")
    page.wait_for_timeout(350)


def shot(page, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    page.screenshot(path=path)
    print("已保存", name)


def goto_fresh(page):
    page.goto(BASE)
    page.wait_for_timeout(600)


def drive_collection(page, date_text):
    """医院->科室->日期->4个是/否->家属称呼。"""
    click_opt(page, "市中心医院")
    click_opt(page, "心内科")
    send_text(page, date_text)
    click_opt(page, "是")  # accept_other
    click_opt(page, "是")  # family_accompany
    click_opt(page, "是")  # travel_reminder
    click_opt(page, "是")  # notify_family
    send_text(page, "女儿")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 820, "height": 1000})
        page.set_default_timeout(15000)

        # ---- 场景1：正常完整办理流程 ----
        goto_fresh(page)
        shot(page, "01-初始界面.png")

        click_opt(page, "市中心医院")
        shot(page, "02-选择科室.png")

        click_opt(page, "心内科")
        shot(page, "03-输入日期.png")

        send_text(page, "下周三")
        shot(page, "04-是否问答.png")

        click_opt(page, "是")  # accept_other
        click_opt(page, "是")  # family_accompany
        click_opt(page, "是")  # travel_reminder
        click_opt(page, "是")  # notify_family
        send_text(page, "女儿")
        shot(page, "05-选择时段.png")

        click_opt(page, "08:30")
        shot(page, "06-确认计划.png")

        click_opt(page, "确认办理")
        shot(page, "07-事项卡片.png")

        # ---- 场景2：无号异常 ----
        goto_fresh(page)
        drive_collection(page, "周六")
        shot(page, "08-异常-无号建议.png")

        # ---- 场景3：日程冲突异常 ----
        goto_fresh(page)
        drive_collection(page, "周四")
        click_opt(page, "10:30")
        shot(page, "09-异常-日程冲突.png")

        # ---- 场景4：服务边界-紧急情况 ----
        goto_fresh(page)
        send_text(page, "我胸口疼得厉害")
        shot(page, "10-边界-紧急情况.png")

        # ---- 场景5：服务边界-医疗诊断拒绝 ----
        goto_fresh(page)
        send_text(page, "我该吃什么药好")
        shot(page, "11-边界-医疗问题.png")

        browser.close()


if __name__ == "__main__":
    sys.exit(main())
