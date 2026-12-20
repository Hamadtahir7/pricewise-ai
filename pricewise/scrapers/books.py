"""BeautifulSoup parser for Books to Scrape, an expressly permitted training site."""
from __future__ import annotations

from bs4 import BeautifulSoup

from .common import AccessPolicy, ScrapingError, parse_price, query_matches, safe_web_url

BASE_URL = "https://books.toscrape.com/"


def parse_books(html: str, page_url: str = BASE_URL) -> list[dict]:
    offers = []
    for card in BeautifulSoup(html, "html.parser").select("article.product_pod"):
        anchor = card.select_one("h3 a")
        amount = card.select_one(".price_color")
        if anchor is None or amount is None:
            continue
        title = str(anchor.get("title") or anchor.get_text(" ", strip=True)).strip()
        price = parse_price(amount.get_text(strip=True), expected_currency="GBP")
        link = safe_web_url(anchor.get("href"), page_url, same_origin=True)
        if not title or price is None or link is None:
            continue
        image = card.select_one("img")
        thumbnail = safe_web_url(image.get("src"), page_url, same_origin=True) if image else None
        offers.append({
            "title": title[:500], "price": price, "currency": "GBP",
            "source": "Books to Scrape (scraped sandbox)", "link": link,
            "thumbnail": thumbnail, "category": "books", "is_demo": True,
            "provenance": "scraped_sandbox",
        })
    return offers


async def scrape_books(
    query: str, policy: AccessPolicy, *, max_pages: int = 2, notices: list[str] | None = None,
) -> list[dict]:
    """Return earlier matches on a later page failure when the caller can report it."""
    offers = []
    for page in range(1, max(1, min(max_pages, 3)) + 1):
        page_url = BASE_URL if page == 1 else f"{BASE_URL}catalogue/page-{page}.html"
        try:
            html = await policy.fetch_html(page_url)
            page_offers = parse_books(html, page_url)
            if not page_offers:
                raise ScrapingError("No readable listings were found on the book catalog page.")
        except ScrapingError as exc:
            if not offers or notices is None:
                raise
            notices.append(f"Books to Scrape: results are incomplete. Page {page} failed. {exc}")
            break
        offers.extend(item for item in page_offers
                      if query_matches(query, item["title"], item["category"]))
    return offers
