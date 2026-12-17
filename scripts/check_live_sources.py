"""Run genuine network scraping separately from the deterministic test suite.

No keys are required. Sandbox prices are samples even though HTML is fetched live.
Run from the repository root: python scripts/check_live_sources.py
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pricewise.services.providers import fetch_live_offers


async def check_sources():
    for query in ("books", "laptop"):
        offers, notices = await fetch_live_offers(query, {"SCRAPING_ENABLED": True, "SERPAPI_KEY": ""})
        print(json.dumps({"query": query, "count": len(offers), "example": offers[0] if offers else None, "notices": notices}, indent=2))
        if not offers:
            raise SystemExit(f"No scraped results for {query}; inspect the reported access or network failure.")


if __name__ == "__main__":
    asyncio.run(check_sources())
