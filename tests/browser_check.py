#!/usr/bin/env python3
"""Optional: opens the demo page in Chrome at two sizes and in both themes. Needs Playwright and Chrome. Run python run.py first.

    python tests/browser_check.py [--shots FOLDER]
"""
import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--shots", type=Path)
ap.add_argument("--page", type=Path, default=Path(__file__).resolve().parent.parent / "output" / "what_changed.html")
a = ap.parse_args()
bad = 0
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome")
    for width, height in ((1280, 860), (390, 844)):
        for theme in ("light", "dark"):
            page, problems = browser.new_page(viewport={"width": width, "height": height}, color_scheme=theme), []
            page.on("pageerror", lambda e: problems.append(str(e)))
            page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
            page.on("request", lambda r: problems.append(r.url) if not r.url.startswith(("file:", "data:")) else None)
            page.goto(a.page.resolve().as_uri())
            page.wait_for_timeout(1800)
            if a.shots:
                page.screenshot(path=a.shots / f"{width}-{theme}.png")
            for state in ("closed", "open"):
                if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                    problems.append(f"the page scrolls sideways with details {state}")
                page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            if a.shots:
                page.screenshot(path=a.shots / f"{width}-{theme}-full.png", full_page=True, clip={"x": 0, "y": 0, "width": width, "height": 4200})
            page.click("#theme")
            if page.evaluate("document.documentElement.dataset.theme") == theme:
                problems.append("the theme button does nothing")
            print("PASS" if not problems else "FAIL", width, theme, *problems)
            bad += len(problems)
            page.close()
    browser.close()
sys.exit(1 if bad else 0)
