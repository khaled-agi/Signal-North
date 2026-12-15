#!/usr/bin/env python3
"""Browser check of the main Signal North site (brief, patterns, regions, enforcement, organizations, sources)."""
import functools
import http.server
import sys
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)
    print(("ok   " if cond else "FAIL ") + msg)


with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in [(1280, 900), (390, 844)]:
        pg = b.new_page(viewport={"width": w, "height": h})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(url + "#brief")
        pg.wait_for_selector("#bBoard tbody tr", timeout=15000)
        check(pg.locator("#bBoard tbody tr").count() >= 10, f"{w}px pattern board has every pattern")
        check(pg.locator("#bRising .pcard").count() >= 1, f"{w}px brief shows patterns to act on")
        check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{w}px no horizontal overflow on brief")
        pg.goto(url + "#patterns/investment"); pg.wait_for_timeout(300)
        check(pg.locator("#pDetail .act li").count() >= 6, f"{w}px pattern page has the action checklist")
        check(pg.locator("#pDetail svg rect").count() >= 5, f"{w}px pattern charts render")
        pg.goto(url + "#regions/BC"); pg.wait_for_timeout(300)
        check(pg.locator("#rTiles .tile").count() == 13, f"{w}px 13 province tiles")
        check("British Columbia" in pg.locator("#rProfile").inner_text(), f"{w}px province profile follows the link")
        pg.locator('[data-m="change_pct"]').click()
        check(pg.locator('[data-m="change_pct"][aria-pressed="true"]').count() == 1, f"{w}px measure toggle")
        pg.goto(url + "#enforcement"); pg.wait_for_timeout(300)
        n_ca = pg.locator("#eTable tbody tr").count()
        pg.select_option("#eC", ""); pg.wait_for_timeout(100)
        check(pg.locator("#eTable tbody tr").count() >= n_ca > 0, f"{w}px enforcement filter")
        pg.goto(url + "#organizations")
        pg.wait_for_selector("#oList .org", timeout=20000)
        pg.fill("#oQ", "Toronto-Dominion"); pg.wait_for_timeout(200)
        check("Toronto-Dominion" in pg.locator("#oList").inner_text(), f"{w}px organization search")
        pg.goto(url + "#sources"); pg.wait_for_timeout(300)
        check(pg.locator("#sTable tbody tr").count() >= 5, f"{w}px source table")
        check(not errs, f"{w}px no JavaScript errors {errs[:2]}")
        pg.close()
    b.close()
server.shutdown()
if fails:
    sys.exit(1)
print("Signal North brief smoke test: PASS")
