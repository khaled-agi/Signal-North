#!/usr/bin/env python3
"""Test the actual public GitHub Pages site after deployment."""
import os
import sys
from playwright.sync_api import sync_playwright

TARGET = os.environ.get("SIGNAL_NORTH_URL", "https://khaled-agi.github.io/Signal-North/classic/")
with sync_playwright() as p:
    browser_type = p.webkit if os.environ.get("BROWSER_ENGINE") == "webkit" else p.chromium
    browser = browser_type.launch(headless=True, args=["--no-sandbox"] if browser_type.name == "chromium" else [])
    page = browser.new_page()
    failures, responses = [], []
    missing = []
    page.on("response", lambda r: missing.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.on("pageerror", lambda err: failures.append("JS: " + str(err)))
    page.on("console", lambda msg: failures.append("CONSOLE: " + msg.text) if msg.type == "error" else None)
    page.on("response", lambda r: responses.append({
        "status": r.status, "url": r.url,
        "cache": r.headers.get("cache-control", ""),
        "etag": r.headers.get("etag", ""),
    }) if ("app.js" in r.url or "events.json" in r.url or "status.json" in r.url or r.url.rstrip("/") == TARGET.rstrip("/")) else None)
    try:
        response = page.goto(TARGET + "?github_pages_probe=20261024", wait_until="domcontentloaded", timeout=30000)
        print("Page:", response.status if response else None, page.url)
        try:
            page.wait_for_function("document.querySelectorAll('.metric').length === 4", timeout=18000)
        except Exception as e:
            print("Dashboard bootstrap failed:", e)
        print("Browser JS errors:", failures)
        print("HTTP response details:", responses)
        print("Dashboard heading:", page.locator("#updated").inner_text())
        print("Metric count:", page.locator(".metric").count())
        print("Event cards:", page.locator("#recent .event").count())
        print("Mapped caption:", page.locator("#mapCaption").inner_text())
        page.wait_for_timeout(2000)
        tiles = page.locator("#map .leaflet-tile").count()
        loaded_tiles = page.locator("#map .leaflet-tile-loaded").count()
        tile_urls = page.locator("#map .leaflet-tile").evaluate_all("(nodes) => nodes.slice(0,4).map(x => x.currentSrc || x.src)")
        print("Map tile images:", tiles, "loaded:", loaded_tiles, "sample URLs:", tile_urls)
        assert not any("basemaps.cartocdn.com" in url for url in tile_urls), "Restricted CARTO tiles still used"
        if tiles and loaded_tiles == 0:
            print("WARNING: Map tiles did not visibly load in this test browser.")
        print("Browser app.js resource:", page.evaluate("""() => Array.from(document.scripts).map(x => x.src)"""))
        # Optional sources may be absent when the upstream site blocks or times out;
        # their source-health file explains the gap and the page degrades gracefully.
        optional = ("us_ofac_sdn_entities", "us_sec_litigation_releases", "obsi_public_report_catalog",
                    "amf_quebec_entities", "bcsc_official_rss", "uk_sanctions_entities", "us_occ_enforcement_actions")
        missing = [m for m in missing if not any(f"/data/{o}.json" in m for o in optional)]
        failures = [f for f in failures if "Failed to load resource" not in f] + missing
        if page.locator(".metric").count() != 4 or failures:
            print("FAIL: metrics =", page.locator(".metric").count(), "errors =", failures, "missing =", missing)
            sys.exit(1)
        print("PUBLIC SITE SMOKE TEST: PASS")
    finally:
        browser.close()
