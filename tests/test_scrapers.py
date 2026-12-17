"""Exercise actual HTML parsing and network policy with deterministic HTTP fixtures."""
import asyncio
import gzip
from pathlib import Path

import httpx
import pytest

from pricewise.scrapers.books import parse_books, scrape_books
from pricewise.scrapers.common import AccessPolicy, MAX_HTML_BYTES, ScrapingError, parse_price, safe_web_url, query_matches
from pricewise.scrapers.webscraper import parse_electronics, scrape_electronics

FIXTURES = Path(__file__).parent / "fixtures"


def test_books_query_does_not_match_notebook_computers():
    assert not query_matches("books", "Asus Notebook Computer", "laptop")
    assert query_matches("books", "A Light in the Attic", "books")
    assert query_matches("Asus laptop", "Asus Notebook Computer", "laptop")


def test_compressed_html_is_not_decompressed_twice():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=gzip.compress(b"<html>compressed product</html>"),
                              headers={"content-type": "text/html", "content-encoding": "gzip"})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            html = await AccessPolicy(client, min_interval=0).fetch_html("https://webscraper.io/test-sites/e-commerce/allinone/computers/laptops")
            assert "compressed product" in html
    asyncio.run(scenario())


def test_books_extract_real_markup_and_skip_missing_or_invalid_fields():
    results = parse_books((FIXTURES / "books.html").read_text())
    assert [r["title"] for r in results] == ["A Light in the Attic", "Tipping the Velvet"]
    assert results[0]["price"] == 51.77
    assert results[0]["currency"] == "GBP"
    assert results[0]["link"] == "https://books.toscrape.com/catalogue/a-light_1000/index.html"
    assert results[0]["thumbnail"] == "https://books.toscrape.com/media/light.jpg"
    assert results[1]["thumbnail"] is None
    assert all(r["is_demo"] and r["provenance"] == "scraped_sandbox" for r in results)


def test_electronics_uses_full_title_and_normalizes_amount():
    results = parse_electronics((FIXTURES / "electronics.html").read_text(), "https://webscraper.io/test-sites/e-commerce/allinone/computers/laptops")
    assert len(results) == 2
    assert results[0]["title"] == "Asus VivoBook Laptop"
    assert results[0]["price"] == 1295.99
    assert results[0]["thumbnail"] == "https://webscraper.io/images/laptop.png"
    assert results[1]["thumbnail"] is None


@pytest.mark.parametrize("value, expected", [("£51.77", 51.77), ("$1,299.00", 1299.0), ("USD 3.50", 3.5), (2, 2.0), ("Â£6.99", 6.99), ("2.99 GBP", 2.99)])
def test_price_normalization(value, expected):
    assert parse_price(value) == expected


@pytest.mark.parametrize("value", [None, True, False, "", "nan", "Infinity", float("inf"), "-1", "0", "£1 - £2", "1.234.56", "12,34", "1000000001", "€4.99"])
def test_invalid_or_nonfinite_prices_are_not_products(value):
    assert parse_price(value) is None


@pytest.mark.parametrize("value", ["javascript:alert(1)", "data:image/png,abc", "https://user:password@example.com/", "https://[invalid/", "https://example.com:8080/", "https://example.com/a b"])
def test_unsafe_product_urls_are_rejected(value):
    assert safe_web_url(value) is None


def test_robots_disallow_prevents_fetching_product_html():
    calls = []
    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, text="User-agent: *\nDisallow: /catalogue/\n")
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ScrapingError, match="robots rules"):
                await AccessPolicy(client, min_interval=0).fetch_html("https://books.toscrape.com/catalogue/page-2.html")
    asyncio.run(scenario())
    assert calls == ["https://books.toscrape.com/robots.txt"]


@pytest.mark.parametrize("status", [401, 403, 429, 500, 302])
def test_inaccessible_robots_fails_closed(status):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(status, headers={"Location": "https://outside.invalid/"})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ScrapingError, match="access policy"):
                await AccessPolicy(client, min_interval=0).fetch_html("https://books.toscrape.com/")
    asyncio.run(scenario())
    assert calls == ["/robots.txt"]


def test_network_timeout_does_not_fetch_without_robots_permission():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        raise httpx.ReadTimeout("timeout", request=request)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ScrapingError, match="could not be reached"):
                await scrape_books("books", AccessPolicy(client, min_interval=0), max_pages=1)
    asyncio.run(scenario())
    assert calls == ["/robots.txt"]


def test_redirects_cannot_bypass_origin_allowlist():
    calls = []
    def handler(request):
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/private"})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
            policy = AccessPolicy(client, min_interval=0)
            with pytest.raises(ScrapingError, match="unavailable page"):
                await policy.fetch_html("https://books.toscrape.com/")
            with pytest.raises(ScrapingError, match="not an approved"):
                await policy.fetch_html("http://127.0.0.1/private")
    asyncio.run(scenario())
    assert len(calls) == 2


def test_successful_scraping_caches_robots_and_filters_query():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=(FIXTURES / "books.html").read_bytes(), headers={"content-type": "text/html; charset=UTF-8"})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            policy = AccessPolicy(client, min_interval=0)
            results = await scrape_books("light", policy, max_pages=1)
            empty = await scrape_books("doesnotexist", policy, max_pages=1)
            assert [r["title"] for r in results] == ["A Light in the Attic"]
            assert empty == []
    asyncio.run(scenario())
    assert calls.count("/robots.txt") == 1


def test_electronics_chooses_bounded_fixed_category_and_filters_brand():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /test-sites/\n")
        return httpx.Response(200, text=(FIXTURES / "electronics.html").read_text(), headers={"content-type": "text/html"})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            results = await scrape_electronics("Asus laptop", AccessPolicy(client, min_interval=0))
            assert len(results) == 1
            assert results[0]["title"] == "Asus VivoBook Laptop"
    asyncio.run(scenario())
    assert calls[-1] == "/test-sites/e-commerce/allinone/computers/laptops"


def test_oversized_and_non_html_responses_are_rejected():
    async def scenario(content, headers, match):
        def handler(request):
            return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, content=content, headers=headers)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ScrapingError, match=match):
                await AccessPolicy(client, min_interval=0).fetch_html("https://books.toscrape.com/")
    asyncio.run(scenario(b"x" * (MAX_HTML_BYTES + 1), {}, "size limit"))
    asyncio.run(scenario(b"{}", {"content-type": "application/json"}, "document type"))


def test_site_crawl_delay_is_honored(monkeypatch):
    delays = []
    async def record_sleep(seconds):
        delays.append(seconds)
    monkeypatch.setattr("pricewise.scrapers.common.asyncio.sleep", record_sleep)
    def handler(request):
        return httpx.Response(200, text="User-agent: *\nCrawl-delay: 2\nAllow: /\n" if request.url.path == "/robots.txt" else "<html></html>", headers={"content-type": "text/plain" if request.url.path == "/robots.txt" else "text/html"})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await AccessPolicy(client, min_interval=0).fetch_html("https://books.toscrape.com/")
    asyncio.run(scenario())
    assert len(delays) == 1 and 1.8 < delays[0] <= 2
