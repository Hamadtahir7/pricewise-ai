"""Readable category and word-overlap ranking ported from the original backend.

This is a transparent heuristic, not a trained AI model. Only strictly cheaper,
same-currency products with meaningful word overlap qualify as alternatives.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from decimal import Decimal

CATEGORY_KEYWORDS = (
    "headphones", "earbuds", "smartwatch", "watch", "laptop", "notebook",
    "phone", "smartphone", "camera", "tablet", "television", "speaker",
    "monitor", "keyboard", "mouse", "coffee maker", "blender", "vacuum",
    "router", "book", "tv",
)


def detect_category(title: str) -> str | None:
    lower = title.lower()
    return next((keyword for keyword in CATEGORY_KEYWORDS if keyword in lower), None)


def word_overlap_score(first: str, second: str) -> float:
    words_a = {word for word in re.split(r"\W+", first.lower()) if len(word) > 2}
    words_b = {word for word in re.split(r"\W+", second.lower()) if len(word) > 2}
    union = words_a | words_b
    return len(words_a & words_b) / len(union) if union else 0.0


def rank_alternatives(title: str, current_price: float, offers: Iterable[Mapping], currency: str = "USD") -> list[dict]:
    if isinstance(current_price, bool) or not isinstance(current_price, (int, float, Decimal)) or not math.isfinite(current_price) or current_price <= 0:
        return []
    scored = []
    seen = set()
    category = detect_category(title)
    for offer in offers:
        candidate_title = str(offer.get("title") or offer.get("name") or "")
        amount = offer.get("price")
        if not candidate_title or candidate_title.casefold() == title.casefold():
            continue
        if offer.get("currency", "USD") != currency:
            continue
        if isinstance(amount, bool) or not isinstance(amount, (int, float, Decimal)) or not math.isfinite(amount) or not 0 < amount < current_price:
            continue
        candidate_category = detect_category(candidate_title)
        if category and candidate_category and category != candidate_category:
            continue
        similarity = word_overlap_score(title, candidate_title)
        if similarity <= 0.05 or candidate_title.casefold() in seen:
            continue
        seen.add(candidate_title.casefold())
        scored.append({**offer, "title": candidate_title, "similarity": round(similarity * 100),
                       "savings": float((Decimal(str(current_price)) - Decimal(str(amount))).quantize(Decimal("0.01")))})
    return sorted(scored, key=lambda item: (-item["similarity"], item["price"]))[:3]
