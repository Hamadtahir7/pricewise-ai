"""Independent HTML scraper for the explicitly educational Web Scraper test site."""
from __future__ import annotations

from bs4 import BeautifulSoup

from .common import AccessPolicy, ScrapingError, parse_price, query_matches, safe_web_url

BASE_URL = "https://webscraper.io"
CATEGORY_PATHS = {
    "laptop": "/test-sites/e-commerce/allinone/computers/laptops",
    "tablet": "/test-sites/e-commerce/allinone/computers/tablets",
    "phone": "/test-sites/e-commerce/allinone/phones/touch",
}


def parse_electronics(html: str, page_url: str, category: str = "laptop") -> list[dict]:
    offers = []
    for card in BeautifulSoup(html, "html.parser").select(".thumbnail"):
        anchor = card.select_one("a.title")
        amount = card.select_one(".price")
        if anchor is None or amount is None:
            continue
        title = str(anchor.get("title") or anchor.get_text(" ", strip=True)).strip()
        price = parse_price(amount.get_text(strip=True), expected_currency="USD")
        link = safe_web_url(anchor.get("href"), page_url, same_origin=True)
        if not title or price is None or link is None:
            continue
        image = card.select_one("img")
        thumbnail = safe_web_url(image.get("src"), page_url, same_origin=True) if image else None
        description = card.select_one(".description")
        offers.append({
            "title": title[:500], "price": price, "currency": "USD",
            "source": "Web Scraper (scraped sandbox)", "link": link,
            "thumbnail": thumbnail, "category": category,
            "description": description.get_text(" ", strip=True)[:1000] if description else "",
            "is_demo": True, "provenance": "scraped_sandbox",
        })
    return offers


async def scrape_electronics(query: str, policy: AccessPolicy) -> list[dict]:
    lower = query.lower()
    category = "tablet" if "tablet" in lower else "phone" if "phone" in lower else "laptop"
    page_url = BASE_URL + CATEGORY_PATHS[category]
    html = await policy.fetch_html(page_url)
    page_offers = parse_electronics(html, page_url, category)
    if not page_offers:
        raise ScrapingError("No readable listings were found on the electronics category page.")
    return [item for item in page_offers
            if query_matches(query, item["title"] + " " + item["description"], category)]
