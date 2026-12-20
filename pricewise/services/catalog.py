"""Product identity, price normalization, persistence and explicit offline samples."""
from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import timedelta
from urllib.parse import quote, urlsplit

import httpx
from flask import current_app
from sqlalchemy import select
from werkzeug.exceptions import BadRequest

from pricewise.models import db, Product, Store, Price, PriceHistory, utcnow
from pricewise.utils import clean_text, money, safe_url

# Hand-authored examples, never passed off as fetched offers or actual retailer prices.
DEMO_PRODUCTS = [
    ("Sony WH-1000XM5 Wireless Noise Cancelling Headphones", "Electronics", "headphones", 279.99),
    ("Soundcore Q30 Wireless Noise Cancelling Headphones", "Electronics", "headphones", 69.99),
    ("JBL Tune 770NC Wireless Headphones", "Electronics", "headphones", 89.99),
    ("Apple Watch SE Smart Watch", "Electronics", "watch", 199.00),
    ("Amazfit Bip 5 Smart Watch", "Electronics", "watch", 79.99),
    ("Lenovo IdeaPad Slim 3 Laptop 16GB 512GB", "Electronics", "laptop", 499.00),
    ("Acer Aspire 3 Laptop 8GB 256GB", "Electronics", "laptop", 349.00),
    ("Ninja Programmable Coffee Maker", "Home Appliances", "coffee", 79.99),
    ("Hamilton Beach Programmable Coffee Maker", "Home Appliances", "coffee", 34.99),
    ("Samsung Galaxy Buds Wireless Earbuds", "Electronics", "earbuds", 99.99),
    ("Anker Soundcore Wireless Earbuds", "Electronics", "earbuds", 39.99),
    ("Samsung Galaxy A35 Smartphone", "Electronics", "phone", 299.00),
    ("Logitech G213 Gaming Keyboard", "Gaming", "keyboard", 49.99),
    ("Redragon K552 Gaming Keyboard", "Gaming", "keyboard", 32.99),
    ("Everyday Cotton Crew Neck T-Shirt", "Fashion", "product", 14.99),
    ("Whole Bean Medium Roast Coffee 1kg", "Groceries", "coffee", 18.99),
    ("Python Programming Student Handbook", "Books", "book", 24.99),
    ("Apple iPhone 14 128GB", "Electronics", "phone", 449.00),
    ("Apple iPhone 15 128GB", "Electronics", "phone", 549.00),
    ("Apple iPhone 15 Pro Max 256GB", "Electronics", "phone", 799.00),
    ("Apple iPhone 16 128GB", "Electronics", "phone", 699.00),
    ("Apple iPhone 16 Pro Max 256GB", "Electronics", "phone", 949.00),
    ("Apple iPhone 17 256GB", "Electronics", "phone", 849.00),
    ("Apple iPhone 17 Pro Max 256GB", "Electronics", "phone", 1099.00),
]


def identity_for(title: str, currency: str, provenance: str) -> str:
    text = "|".join([" ".join(title.lower().split()), currency, provenance])
    return hashlib.sha256(text.encode()).hexdigest()


def history_data(product: Product) -> list[dict]:
    return [{"price": float(point.price), "recordedAt": point.recorded_at.isoformat(), "currency": product.currency, "is_demo": product.is_demo} for point in product.price_history[-90:]]


def serialize_product(product: Product) -> dict:
    offers = sorted(product.prices, key=lambda row: row.price + row.shipping_cost)
    best = offers[0] if offers else None
    return {
        "id": product.id, "name": product.name, "title": product.name,
        "category": product.category, "image": product.image or "/static/images/product.svg",
        "thumbnail": product.image or "/static/images/product.svg",
        "currency": product.currency, "is_demo": product.is_demo, "provenance": product.provenance,
        "rating": (product.specs or {}).get("rating"), "description": (product.specs or {}).get("description", ""),
        "price": float(best.price) if best else None,
        "source": best.store.name if best else "No current offer",
        "link": best.link if best else None,
        "fetchedAt": best.fetched_at.isoformat() if best else None,
        "offers": [{"id": row.id, "store": row.store.name, "source": row.store.name,
                    "price": float(row.price), "shippingCost": float(row.shipping_cost),
                    "deliveryDays": row.delivery_days, "currency": product.currency,
                    "link": row.link, "is_demo": product.is_demo,
                    "fetchedAt": row.fetched_at.isoformat()} for row in offers],
        "history": history_data(product),
    }


def persist_offers(offers: list[dict], record_history: bool = True) -> list[Product]:
    """Group identical titles only; never merge currencies or data provenance."""
    products: dict[str, Product] = {}
    touched_stores: dict[str, Store] = {}
    touched_pairs: set[tuple[str, str]] = set()
    for offer in offers:
        try:
            title = clean_text(offer.get("title"), "Product name", 1, 500)
            price_value = money(offer.get("price"))
            source = clean_text(offer.get("source"), "Retailer", 1, 200)
            currency = str(offer.get("currency", "USD")).upper()
            if len(currency) != 3 or not currency.isalpha():
                continue
            provenance = str(offer.get("provenance") or ("demo" if offer.get("is_demo") else "serpapi"))
            key = identity_for(title, currency, provenance)
        except BadRequest:
            continue
        product = products.get(key) or db.session.scalar(select(Product).where(Product.identity == key))
        if product is None:
            product = Product(identity=key, name=title, category=str(offer.get("category") or "general")[:80],
                              currency=currency, image=safe_url(offer.get("thumbnail"), allow_local=True),
                              is_demo=bool(offer.get("is_demo")), provenance=provenance,
                              specs={key: offer[key] for key in ("rating", "description", "delivery") if offer.get(key) is not None})
            db.session.add(product)
            db.session.flush()
        products[key] = product
        store = touched_stores.get(source) or db.session.scalar(select(Store).where(Store.name == source))
        if store is None:
            link = safe_url(offer.get("link"))
            parsed = urlsplit(link) if link else None
            store = Store(name=source, base_url=f"{parsed.scheme}://{parsed.netloc}" if parsed else None)
            db.session.add(store)
            db.session.flush()
        touched_stores[source] = store
        row = db.session.scalar(select(Price).where(Price.product_id == product.id, Price.store_id == store.id))
        if row is None:
            row = Price(product=product, store=store, price=price_value)
            db.session.add(row)
        row.price = price_value
        row.link = safe_url(offer.get("link"))
        row.fetched_at = utcnow()
        touched_pairs.add((product.id, store.id))
        db.session.flush()
    # A refreshed batch is the complete currently observed set for each product.
    # Removing absent offers prevents stale prices from being shown as today's low.
    for product in products.values():
        for row in list(product.prices):
            if (product.id, row.store_id) not in touched_pairs:
                product.prices.remove(row)
    if record_history:
        for product in products.values():
            if product.prices:
                db.session.add(PriceHistory(product=product, price=min(p.price for p in product.prices)))
    db.session.flush()
    return list(products.values())


def seed_demo_catalog() -> None:
    # Add new samples on existing installations without resetting saved history.
    existing = set(db.session.scalars(select(Product.identity).where(Product.provenance == "demo")))
    for title, category, image, amount in DEMO_PRODUCTS:
        if identity_for(title, "USD", "demo") in existing:
            continue
        offers = [{"title": title, "price": round(amount * factor, 2), "currency": "USD",
                   "category": category, "thumbnail": f"/static/images/{image}.svg",
                   "source": store, "is_demo": True, "provenance": "demo", "link": None}
                  for store, factor in [("Sample Store A", 1), ("Sample Store B", 1.08), ("Sample Store C", 1.15)]]
        product = persist_offers(offers, record_history=False)[0]
        for day, factor in enumerate([1.19, 1.15, 1.17, 1.10, 1.08, 1.04, 1.0]):
            db.session.add(PriceHistory(product=product, price=money(round(amount * factor, 2)), recorded_at=utcnow() - timedelta(days=6-day)))
    db.session.commit()


def _demo_terms(text: str) -> set[str]:
    text = re.sub(r"\bi[\s-]*phones?(?=\d|\b)", "iphone ", text.casefold())
    text = re.sub(r"(?<=\d)\s+gb\b", "gb", text)
    text = re.sub(r"\bsmart\s*watch(es)?\b", "smart watch", text)
    text = re.sub(r"\bwatches\b", "watch", text)
    return set(re.findall(r"[^\W_]+", text))


def demo_search(query: str) -> list[dict]:
    words = _demo_terms(query)
    if not words:
        return []
    matches = []
    for product in db.session.scalars(select(Product).where(Product.provenance == "demo")):
        terms = _demo_terms(f"{product.name} {product.category}")
        if terms & {"iphone", "smartphone"}:
            terms.update({"phone", "phones", "smartphone", "smartphones"})
        if all(word in terms or word + "s" in terms or
               (word.endswith("s") and word[:-1] in terms) for word in words):
            matches.append(serialize_product(product))
    return sorted(matches, key=lambda item: item["price"] or float("inf"))


def _search_mode(requested: str | None) -> str:
    selected = requested or current_app.config["MODE"]
    if selected not in {"demo", "live", "auto"}:
        raise BadRequest("Mode must be demo, live, or auto.")
    # Old bookmarks and search forms may still carry mode=demo or mode=auto.
    return "live" if current_app.config["RETAIL_ONLY"] else selected


def search_catalog(query: str, mode: str | None = None) -> dict:
    mode = _search_mode(mode)
    if mode == "demo":
        return {"results": demo_search(query), "source_mode": "demo", "notice": "Demo mode: illustrative sample prices, not live retailer offers."}
    from pricewise.services.providers import fetch_live_offers
    retail_only = current_app.config["RETAIL_ONLY"]
    if retail_only and not (current_app.config.get("SERPAPI_KEY") or "").strip():
        return {"results": [], "source_mode": "live", "notice": "Retail search needs a SerpAPI key.",
                "warnings": ["SerpAPI is not configured."]}
    offers, errors = asyncio.run(fetch_live_offers(query, dict(current_app.config)))
    if retail_only:
        offers = [offer for offer in offers if offer.get("provenance") == "serpapi" and not offer.get("is_demo")]
    products = persist_offers(offers)
    db.session.commit()
    if retail_only:
        notice = "Google Shopping US listings. Check the final price and availability with the retailer."
        if not products:
            notice = " ".join(errors) if errors else "No priced US listings matched this search. Try a brand or model name."
        return {"results": [serialize_product(p) for p in products], "source_mode": "live",
                "notice": notice, "warnings": errors}
    if products:
        sandbox = all(product.is_demo for product in products)
        notice = "Live HTML scraping of sandbox websites: prices are samples." if sandbox else "Live provider results. Check price, shipping and availability with the retailer."
        if errors:
            notice += " Some sources were unavailable."
        return {"results": [serialize_product(p) for p in products], "source_mode": "scraped_sandbox" if sandbox else "live", "notice": notice, "warnings": errors}
    if mode == "auto":
        return {"results": demo_search(query), "source_mode": "demo", "notice": "No live results were available. Showing clearly labelled offline demo prices.", "warnings": errors}
    return {"results": [], "source_mode": "live", "notice": "No live results were available. Try books, laptops or phones for the scraping sandbox, or configure SerpAPI.", "warnings": errors}


def trending_deals(mode: str | None = None) -> dict:
    selected = _search_mode(mode)
    if selected == "demo":
        names = [DEMO_PRODUCTS[index][0] for index in (0, 3, 5, 7)]
        products = list(db.session.scalars(select(Product).where(Product.name.in_(names), Product.provenance == "demo")))
        products.sort(key=lambda p: names.index(p.name))
        return {"results": [serialize_product(p) for p in products], "source_mode": "demo", "notice": "Demo mode: illustrative sample prices, not live retailer offers."}
    if current_app.config.get("SERPAPI_KEY"):
        from pricewise.services.providers import fetch_serpapi
        config = dict(current_app.config)

        async def fetch_categories():
            timeout = max(1.0, min(config["HTTP_TIMEOUT"], 30.0))
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=min(timeout, 5.0)), transport=config.get("HTTPX_TRANSPORT")) as client:
                return await asyncio.gather(*(fetch_serpapi(query, client, config["SERPAPI_KEY"]) for query in
                    ("wireless noise cancelling headphones", "smart watch", "laptop", "coffee maker")), return_exceptions=True)
        cheapest = []
        for outcome in asyncio.run(fetch_categories()):
            if isinstance(outcome, list) and outcome:
                # The original US Shopping query is compared only in USD.
                comparable = [offer for offer in outcome if offer["currency"] == "USD"]
                if comparable:
                    cheapest.append(min(comparable, key=lambda offer: offer["price"]))
        if cheapest:
            products = persist_offers(cheapest)
            db.session.commit()
            return {"results": [serialize_product(p) for p in products], "source_mode": "live", "notice": "Live trending picks across headphones, watches, laptops and coffee makers. Verify final prices with the retailer."}
    if current_app.config["RETAIL_ONLY"]:
        return {"results": [], "source_mode": "live",
                "notice": "Trending offers are unavailable right now. Search for a product above."}
    # Without credentials the HTML sandbox can still demonstrate live scraping.
    data = search_catalog("laptop", selected)
    data["results"] = sorted(data["results"], key=lambda p: (p["currency"], p["price"] or float("inf")))[:4]
    return data
