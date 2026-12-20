"""Concurrent, isolated live sources: SerpAPI plus independently parsed HTML.

Sandbox prices come from real HTTP responses, but are *always* marked as sample
prices. Only credentialed SerpAPI results may be described as live retail offers.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

import httpx

from pricewise.scrapers import scrape_books, scrape_electronics
from pricewise.scrapers.common import AccessPolicy, ScrapingError, parse_money, safe_web_url

logger = logging.getLogger(__name__)
SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


class ProviderError(Exception):
    """Safe, user-facing explanation of a provider failure, without API credentials."""


def _serpapi_price(display: object, extracted: object) -> tuple[float, str] | None:
    """Require both fields to agree when a shopping result supplies two prices."""
    has_display = display is not None and (not isinstance(display, str) or bool(display.strip()))
    primary = parse_money(display if has_display else extracted)
    if primary is None:
        return None
    amount, label = primary
    currency = label or "USD"  # US shopping query
    if has_display and extracted is not None:
        other = parse_money(extracted)
        if other is None or other[0] != amount or other[1] not in (None, currency):
            return None
    return amount, currency


def normalize_serpapi_item(item: object) -> dict | None:
    """Normalize Google Shopping fields without inventing absent prices or links."""
    if not isinstance(item, Mapping):
        return None
    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    parsed = _serpapi_price(item.get("price"), item.get("extracted_price"))
    if parsed is None:
        return None
    price, currency = parsed
    link = safe_web_url(item.get("link")) or safe_web_url(item.get("product_link"))
    return {
        "title": title.strip()[:500], "price": price, "currency": currency,
        "source": str(item.get("source") or "Google Shopping")[:200], "link": link,
        "thumbnail": safe_web_url(item.get("thumbnail")),
        "category": "general", "is_demo": False, "provenance": "serpapi",
        "rating": item.get("rating") if isinstance(item.get("rating"), (int, float)) else None,
        "delivery": str(item.get("delivery") or "")[:500],
    }


async def fetch_serpapi(query: str, client: httpx.AsyncClient, api_key: str) -> list[dict]:
    """Consume the original Google Shopping API with a bounded response and timeout."""
    try:
        async with client.stream(
            "GET", SERPAPI_ENDPOINT,
            params={"engine": "google_shopping", "q": query, "api_key": api_key, "gl": "us", "hl": "en"},
            timeout=client.timeout, follow_redirects=False,
        ) as response:
            if response.status_code in {401, 403}:
                raise ProviderError("Access denied. Check the SerpAPI key and account permissions.")
            if response.status_code == 429:
                raise ProviderError("Search limit reached. Check the SerpAPI quota or try again later.")
            if 500 <= response.status_code < 600:
                raise ProviderError("Shopping search is temporarily unavailable. Try again later.")
            if response.status_code != 200:
                raise ProviderError("SerpAPI declined the search request.")
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > 2_000_000:
                    raise ProviderError("SerpAPI response exceeded the safe size limit.")
        parsed = httpx.Response(200, content=bytes(content)).json()
        if not isinstance(parsed, dict) or parsed.get("error"):
            raise ProviderError("SerpAPI could not complete this search.")
        results = parsed.get("shopping_results", [])
        if not isinstance(results, list):
            raise ProviderError("SerpAPI returned an unexpected result format.")
        return [offer for item in results[:100] if (offer := normalize_serpapi_item(item))]
    except httpx.TimeoutException:
        raise ProviderError("Shopping search timed out. Try again later.") from None
    except httpx.HTTPError:
        raise ProviderError("SerpAPI could not be reached. Try again later.") from None
    except (ValueError, TypeError):
        raise ProviderError("SerpAPI returned an invalid response.") from None


def _enabled(value: object) -> bool:
    return value is True or (isinstance(value, str) and value.lower() in {"1", "true", "yes", "on"})


def _best_store_offers(offers: list[dict]) -> list[dict]:
    """Choose the lowest listing per product and retailer within this refresh."""
    best: dict[tuple[str, str, str, str], dict] = {}
    for offer in offers:
        title = " ".join(offer["title"].lower().split())
        store = " ".join(offer["source"].casefold().split())
        key = (title, store, offer["currency"], offer["provenance"])
        previous = best.get(key)
        if previous is None or offer["price"] < previous["price"] or (
            offer["price"] == previous["price"] and offer.get("link") and not previous.get("link")
        ):
            # Keep the URL and delivery details from the winning listing together.
            best[key] = offer
    return list(best.values())


async def fetch_live_offers(query: str, config: Mapping[str, Any]) -> tuple[list[dict], list[str]]:
    """Fetch independent sources concurrently; report partial failures as safe notices.

    No database work belongs in these coroutines. The synchronous Flask service
    persists the normalized results after ``asyncio.run`` completes. A custom
    HTTPX_TRANSPORT is accepted for deterministic, network-free tests only.
    """
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ValueError("Enter a search query between 1 and 200 characters.")
    query = query.strip()
    jobs = []
    names = []
    notices: list[str] = []
    key = str(config.get("SERPAPI_KEY") or "").strip()
    scraping_enabled = _enabled(config.get("SCRAPING_ENABLED", True))
    transport = config.get("HTTPX_TRANSPORT")
    timeout = max(1.0, min(float(config.get("HTTP_TIMEOUT", 10)), 30.0))
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=min(timeout, 5.0)), follow_redirects=False,
        limits=httpx.Limits(max_connections=6, max_keepalive_connections=4),
        transport=transport,
    ) as client:
        if key:
            names.append("SerpAPI")
            jobs.append(fetch_serpapi(query, client, key))
        if scraping_enabled:
            # Pacing is a fixed policy, never controlled by untrusted request parameters.
            policy = AccessPolicy(client, timeout=timeout)
            names.extend(["Books to Scrape", "Web Scraper"])
            jobs.extend([scrape_books(query, policy, notices=notices), scrape_electronics(query, policy)])
        if not jobs:
            return [], ["No live providers are enabled. Configure SerpAPI or enable educational HTML scraping."]
        outcomes = await asyncio.gather(*jobs, return_exceptions=True)
    offers = []
    for name, outcome in zip(names, outcomes):
        if isinstance(outcome, BaseException):
            if isinstance(outcome, asyncio.CancelledError):
                raise outcome
            # Avoid logging original exceptions because HTTPX URLs can carry API keys.
            logger.warning("Product provider unavailable: %s (%s)", name, type(outcome).__name__)
            if isinstance(outcome, (ScrapingError, ProviderError)):
                notices.append(f"{name}: {outcome}")
            else:
                notices.append(f"{name}: this source is temporarily unavailable.")
        else:
            offers.extend(outcome)
    unique = _best_store_offers(offers)
    if any(item["provenance"] == "scraped_sandbox" for item in unique):
        notices.append("HTML was scraped live from educational sandbox websites. Their prices are sample values, not real retail offers.")
    if not key:
        notices.append("SerpAPI is not configured; real retailer shopping results are unavailable.")
    return unique, notices
