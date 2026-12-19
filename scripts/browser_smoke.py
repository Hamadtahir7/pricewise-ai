"""Exercise the actual UI with local Chrome. Start launcher.py before running.

Optional development dependency: playwright (included in requirements-dev.txt).
Run: python scripts/browser_smoke.py --url http://127.0.0.1:5055
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from uuid import uuid4

from playwright.sync_api import sync_playwright, expect


def run(base_url: str, browser_path: str | None = None):
    artifacts = Path("artifacts")
    artifacts.mkdir(exist_ok=True)
    problems = []
    with sync_playwright() as playwright:
        options = {"headless": True}
        if browser_path:
            options["executable_path"] = browser_path
        else:
            options["channel"] = "chrome"
        browser = playwright.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
        page.goto(base_url, wait_until="networkidle")
        expect(page.get_by_role("heading", name="Compare Prices with AI Precision")).to_be_visible()
        assert page.locator(".product-card").count() == 4
        assert page.locator("img").evaluate_all("images => images.every(i => i.complete && i.naturalWidth > 0)")
        page.screenshot(path=str(artifacts / "home-desktop.png"), full_page=True)
        page.get_by_role("link", name="Sign Up", exact=True).first.click()
        page.get_by_label("Full Name").fill("Browser Student")
        page.get_by_label("Email Address").fill(f"browser-{uuid4().hex[:8]}@example.test")
        page.get_by_label("Password", exact=True).fill("Browser-Pass-2026!")
        page.get_by_role("button", name="Continue", exact=False).click()
        expect(page.get_by_role("heading", name="Dashboard", exact=True)).to_be_visible()
        page.goto(base_url + "/search?q=Sony+WH-1000XM5", wait_until="networkidle")
        expect(page.locator(".top-pick h1")).to_contain_text("Sony")
        assert page.locator(".price-chart svg").count() == 1
        assert page.locator(".retailer-table tbody tr").count() == 3
        page.screenshot(path=str(artifacts / "comparison-desktop.png"), full_page=True)
        page.get_by_role("button", name="Save Sony", exact=False).click()
        expect(page.locator(".flash-success")).to_contain_text("wishlist")
        page.locator(".alert-details summary").click()
        target = page.get_by_label("Target price (USD)")
        for value, message in [("0", "at least"), ("1.234", "decimal places"), ("", "Enter a target")]:
            target.fill(value)
            page.locator(".alert-form button").click()
            expect(page.locator("#target-price-error")).to_contain_text(message)
            expect(target).to_be_focused()
        target.fill("280")
        expect(page.locator("#target-price-error")).to_be_empty()
        page.locator(".alert-form").get_by_role("button", name="Save", exact=True).click()
        page.goto(base_url + "/dashboard/alerts", wait_until="networkidle")
        expect(page.locator(".status-active")).to_be_visible()
        page.get_by_role("button", name="Check tracked prices now", exact=False).click()
        expect(page.locator(".notification-row")).to_contain_text("Demo/sample alert")
        expect(page.locator(".status-triggered")).to_be_visible()
        page.get_by_role("button", name="Mark read", exact=False).click()
        expect(page.locator(".notification-row.unread")).to_have_count(0)
        page.screenshot(path=str(artifacts / "dashboard-desktop.png"), full_page=True)
        page.goto(base_url + "/dashboard", wait_until="networkidle")
        expect(page.locator(".drop-summary")).to_contain_text("Sample")
        expect(page.locator(".drop-total strong")).to_have_text("$53.20")
        expect(page.locator(".price-drop")).to_contain_text("$53.20")
        page.screenshot(path=str(artifacts / "savings-desktop.png"), full_page=True)
        for width in (320, 390, 768):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
            expect(page.locator(".drop-total")).to_be_visible()
            expect(page.locator(".saved-actions a")).to_be_visible()
            page.screenshot(path=str(artifacts / f"savings-{width}.png"), full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(base_url + "/dashboard/history", wait_until="networkidle")
        expect(page.locator(".search-history-list")).to_contain_text("Sony")
        page.get_by_role("button", name="Clear history", exact=False).click()
        expect(page.locator(".search-history-list")).to_contain_text("No searches yet")
        page.goto(base_url + "/dashboard/wishlist", wait_until="networkidle")
        page.get_by_role("button", name="Remove Sony", exact=False).click()
        expect(page.locator(".empty-state")).to_contain_text("No saved products yet")
        page.goto(base_url + "/search?q=headphones&max_price=100&sort=price_desc", wait_until="networkidle")
        expect(page.locator(".top-pick h1")).to_contain_text("JBL")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(base_url, wait_until="networkidle")
        page.get_by_role("button", name="Toggle navigation").click()
        expect(page.locator("#mobile-nav")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Mobile horizontal overflow"
        page.screenshot(path=str(artifacts / "home-mobile.png"), full_page=True)
        page.goto(base_url + "/search?q=headphones", wait_until="networkidle")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Comparison horizontal overflow"
        page.screenshot(path=str(artifacts / "comparison-mobile.png"), full_page=True)
        browser.close()
    if problems:
        raise AssertionError("Browser errors: " + "; ".join(problems))
    print("Browser smoke passed: registration, search, chart, comparison, filters, wishlist, alerts, notifications, history, responsive layout; no console errors.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5055")
    parser.add_argument("--browser-path")
    args = parser.parse_args()
    run(args.url.rstrip("/"), args.browser_path)
