"""Provider isolation, genuine async concurrency and transparent cheaper alternatives."""
import asyncio
from pathlib import Path

import httpx
import pytest

from pricewise.services.providers import ProviderError, fetch_live_offers, fetch_serpapi, normalize_serpapi_item
from pricewise.services.recommendations import detect_category, rank_alternatives, word_overlap_score

FIXTURES = Path(__file__).parent / "fixtures"


def test_serpapi_consumption_sends_original_google_shopping_parameters():
    captured = []
    def handler(request):
        captured.append(request)
        return httpx.Response(200, json={"shopping_results": [
            {"title": "Sony Headphones", "extracted_price": 99.5, "source": "Shop", "product_link": "https://shop.example/product", "thumbnail": "https://shop.example/image.png", "price": "$99.50"},
            {"title": "No price"}, {"title": "Invalid", "extracted_price": -4},
        ]})
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            offers = await fetch_serpapi("headphones", client, "fixture-only-key")
            assert len(offers) == 1
            assert offers[0]["price"] == 99.5
            assert offers[0]["link"] == "https://shop.example/product"
            assert offers[0]["is_demo"] is False
    asyncio.run(scenario())
    assert captured[0].url.params["engine"] == "google_shopping"
    assert captured[0].url.params["q"] == "headphones"
    assert captured[0].url.params["api_key"] == "fixture-only-key"


def test_serpapi_failures_do_not_expose_secrets():
    def handler(request):
        raise httpx.ReadTimeout(f"secret in request {request.url}", request=request)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ProviderError) as error:
                await fetch_serpapi("laptop", client, "do-not-print-this")
            assert "do-not-print-this" not in str(error.value)
    asyncio.run(scenario())


@pytest.mark.parametrize("payload", [{"error": "bad key"}, {"shopping_results": {}}, [1], None])
def test_serpapi_rejects_malformed_provider_payload(payload):
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))) as client:
            with pytest.raises(ProviderError):
                await fetch_serpapi("books", client, "fixture-key")
    asyncio.run(scenario())


def test_normalization_handles_missing_images_unsafe_links_and_currency():
    result = normalize_serpapi_item({"title": " A Product ", "price": "£12.50", "extracted_price": 12.5, "link": "javascript:alert(1)"})
    assert result["title"] == "A Product"
    assert result["currency"] == "GBP"
    assert result["thumbnail"] is None and result["link"] is None
    assert normalize_serpapi_item({"title": "Euro", "price": "€12.50", "extracted_price": 12.5}) is None
    assert normalize_serpapi_item("invalid") is None


def test_live_sources_are_concurrent_and_isolate_partial_failure(monkeypatch):
    started = set()
    rendezvous = None
    async def source(name):
        started.add(name)
        if len(started) == 3:
            rendezvous.set()
        await asyncio.wait_for(rendezvous.wait(), timeout=1)
        if name == "serpapi":
            raise ProviderError("Test provider unavailable.")
        return [{"title": name + " Laptop", "price": 10.0, "currency": "USD", "source": name,
                 "link": "https://webscraper.io/product/1", "thumbnail": None, "is_demo": True, "provenance": "scraped_sandbox"}]
    monkeypatch.setattr("pricewise.services.providers.fetch_serpapi", lambda *a, **kw: source("serpapi"))
    monkeypatch.setattr("pricewise.services.providers.scrape_books", lambda *a, **kw: source("books"))
    monkeypatch.setattr("pricewise.services.providers.scrape_electronics", lambda *a, **kw: source("electronics"))
    async def scenario():
        nonlocal rendezvous
        rendezvous = asyncio.Event()
        offers, notices = await fetch_live_offers("laptop", {"SERPAPI_KEY": "fixture-key", "SCRAPING_ENABLED": True})
        assert len(offers) == 2
        assert any("SerpAPI" in notice for notice in notices)
        assert any("sample values" in notice for notice in notices)
    asyncio.run(scenario())
    assert started == {"serpapi", "books", "electronics"}


def test_mocked_live_pipeline_performs_robots_and_html_requests():
    calls = []
    def handler(request):
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "books.toscrape.com":
            return httpx.Response(200, content=(FIXTURES / "books.html").read_bytes())
        return httpx.Response(200, content=(FIXTURES / "electronics.html").read_bytes())
    offers, notices = asyncio.run(fetch_live_offers("laptop", {"HTTPX_TRANSPORT": httpx.MockTransport(handler)}))
    assert len(offers) == 2
    assert all(item["is_demo"] for item in offers)
    assert sum("robots.txt" in url for url in calls) == 2
    assert any("SerpAPI is not configured" in notice for notice in notices)


def test_all_network_failures_return_no_prices_with_explanations():
    def handler(request):
        raise httpx.ConnectError("network unavailable", request=request)
    offers, notices = asyncio.run(fetch_live_offers("books", {"HTTPX_TRANSPORT": httpx.MockTransport(handler)}))
    assert offers == []
    assert len(notices) == 3


def test_disabled_providers_do_not_make_network_calls():
    def fail_if_called(request):
        raise AssertionError("Unexpected network request")
    offers, notices = asyncio.run(fetch_live_offers("books", {"SCRAPING_ENABLED": False, "HTTPX_TRANSPORT": httpx.MockTransport(fail_if_called)}))
    assert offers == []
    assert notices and "No live providers" in notices[0]


@pytest.mark.parametrize("query", ["", "   ", "x" * 201, None, []])
def test_provider_query_validation(query):
    with pytest.raises(ValueError):
        asyncio.run(fetch_live_offers(query, {}))


def test_word_overlap_matches_original_jaccard_algorithm():
    assert word_overlap_score("Sony Wireless Headphones", "Sony Headphones") == pytest.approx(2 / 3)
    assert word_overlap_score("a b", "a b") == 0
    assert detect_category("Sony noise-cancelling headphones") == "headphones"
    assert detect_category("Unknown object") is None


def test_alternatives_are_strictly_cheaper_same_currency_and_distinct():
    offers = [
        {"title": "Sony Wireless Headphones", "price": 100, "currency": "USD"},
        {"title": "Sony Budget Headphones", "price": 50, "currency": "USD"},
        {"title": "Sony Premium Headphones", "price": 150, "currency": "USD"},
        {"title": "Sony British Headphones", "price": 10, "currency": "GBP"},
        {"title": "Sony Laptop", "price": 15, "currency": "USD"},
        {"title": "Sony Budget Headphones", "price": 50, "currency": "USD"},
        {"title": "Bose Wireless Headphones", "price": 80, "currency": "USD"},
    ]
    results = rank_alternatives("Sony Wireless Headphones", 100, offers)
    assert {r["title"] for r in results} == {"Sony Budget Headphones", "Bose Wireless Headphones"}
    assert {r["savings"] for r in results} == {50.0, 20.0}
    assert all(0 < r["similarity"] <= 100 for r in results)
    assert rank_alternatives("Sony Wireless Headphones", float("nan"), offers) == []
