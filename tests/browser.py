"""用 Playwright 與本機靜態伺服器檢查位置隱私、搜尋、關聯圖和錯誤復原。"""
import os
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def smoke(browser, base, width):
    context = browser.new_context(
        viewport={"width": width, "height": 850},
        is_mobile=width < 640, has_touch=width < 640,
        geolocation={"latitude": 25.03286, "longitude": 121.529726, "accuracy": 50},
        permissions=["geolocation"],
    )
    page = context.new_page()
    page.set_default_timeout(20000)
    requests, errors = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url))
    q = page.locator

    def click(op):
        q(f'[data-do="{op}"]:visible').first.click()

    def loaded():
        q("#coverage").filter(has_text="國家與地區").wait_for()

    def no_private_state():
        assert page.evaluate("JSON.stringify(localStorage)+JSON.stringify(sessionStorage)") == "{}{}"
        assert page.url.split("#")[-1] in ("home", "list", "graph", "saved")
        assert page.evaluate("history.state === null")
        assert all(r.startswith(base) and "121.529" not in r and "25.032" not in r for r in requests)
        assert not errors, errors

    try:
        page.goto(base)
        loaded()
        assert page.evaluate("""() => {
          const rect = e => e.getBoundingClientRect()
          const map = rect(document.querySelector('.atlas'))
          const button = rect(document.querySelector('.mapnote button'))
          const labels = [...document.querySelectorAll('.pin span')]
          return button.top >= map.bottom + 8 && labels.length === 9 &&
              labels.every(e => rect(e).width > 0 && rect(e).bottom < button.top)
        }""")
        assert not any('album.json' in url or '.jpg' in url for url in requests)
        click("audit")
        q(".coverage-list").locator("..").locator("summary").click()
        assert q(".coverage-list button").count() == 22
        assert "/ 368" in q("#body article").inner_text()
        assert page.evaluate("""() => {
          const dialog = document.querySelector('dialog')
          return dialog.scrollWidth <= dialog.clientWidth + 1
        }""")
        click("close")
        q(".mapnote button").click()
        q('#hits .chips [data-v=JP]').click()
        q('#hits [data-do=selectArea]').first.wait_for()
        assert "日本" in q("#hits").inner_text()
        q('dialog .close').click()
        q("#featured").scroll_into_view_if_needed()
        page.wait_for_function("""() => document.querySelectorAll('#featured img').length===4""")
        click('roll')
        page.wait_for_function("""() => [...document.querySelectorAll('#featured img')].filter(
            i => i.src.startsWith('data:image/webp') && i.naturalWidth>0).length===4""")
        assert sum('album.json' in url for url in requests)==1
        assert not any('.jpg' in url for url in requests)
        click("zone")
        for key, name in [("city", "台北市"), ("district", "大安區"), ("street", "永康街")]:
            q(f"[data-level={key}]").select_option(name)
        assert "永康街" in q(".list-summary").inner_text()
        click("localGraph")
        q(".choice").nth(1).click()
        assert "距離" in q("#explanation").inner_text()
        assert "口味" in q("#explanation").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        q(".math summary").first.click()
        assert "候選店資料" in q(".math").first.inner_text()
        click("continue")
        click("backList")
        assert q("[data-level=street]").input_value() == "永康街"
        click("nearby")
        q(".list-summary").filter(has_text="距離我").wait_for()
        click("localMap")
        click("close")
        click("clearArea")
        click("openSearch")
        q("#find").fill("臺北市大安區永康街")
        q("#hits .area").filter(has_text="永康街").first.click()
        assert "永康街" in q(".list-summary").inner_text()
        no_private_state()
        page.reload()
        q("#keyword").wait_for()
        assert q("#keyword").input_value() == ""
        assert not q("[data-level=street]").count()
        no_private_state()
        page.goto(base + "#graph/tw-yongkang-beef")
        q(".choice").first.wait_for()
        no_private_state()
        page.reload()
        q(".choice").first.wait_for()
        no_private_state()
    finally:
        context.close()


def failures(browser, base):
    page = browser.new_page()
    page.set_default_timeout(18000)
    q = page.locator
    page.add_init_script("""Object.defineProperty(navigator,'geolocation',
        {value:{getCurrentPosition:(_,error)=>error({code:1})}})""")
    page.route("**/tw-00.bin*", lambda r: r.abort())
    page.goto(base)
    q("#loadState [data-do=retry]").wait_for()
    assert q(".story").count() > 0
    page.unroute("**/tw-00.bin*")
    q("#loadState [data-do=retry]").click()
    q("#coverage").filter(has_text="國家與地區").wait_for()
    q(".quick [data-do=nearby]").click()
    q(".browse [role=status]").filter(has_text="未取得位置").wait_for()
    q("[data-level=country]").select_option("TW")
    q("[data-level=city]").select_option("台北市")
    q("#keyword").fill("zzzz-no-match-000")
    q("#list .empty").wait_for()
    q("[data-do=clearArea]").click()
    q("#list .item").first.wait_for()
    page.close()


if __name__ == "__main__":
    handler = functools.partial(Handler, directory=ROOT)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}/"
        browser = pw.chromium.launch(executable_path=os.getenv("AJI_CHROMIUM"))
        try:
            for width in (390, 1440):
                smoke(browser, base, width)
            failures(browser, base)
        finally:
            browser.close()
            server.shutdown()
        print("Browser tests passed")

