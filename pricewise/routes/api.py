"""REST endpoints retaining the original PriceWise API paths."""
from __future__ import annotations

from babel.numbers import get_currency_precision
from flask import Blueprint, current_app, g, jsonify, request, session
from sqlalchemy import select, delete
from werkzeug.exceptions import BadRequest

from pricewise.models import db, Product, Wishlist, PriceAlert, SearchHistory, Notification
from pricewise.security import csrf_token, establish_session, issue_token, login_required
from pricewise.services.accounts import register_user, authenticate_user, get_product, add_wishlist, set_alert, dashboard_data, owned_record, serialize_wishlist, serialize_alert
from pricewise.services.catalog import search_catalog, trending_deals, serialize_product, history_data, identity_for
from pricewise.services.currency import conversion_factors, countries, resolve_country
from pricewise.services.recommendations import detect_category, rank_alternatives
from pricewise.services.tracking import run_price_tracker
from pricewise.utils import clean_text, money, safe_url

api = Blueprint("api", __name__, url_prefix="/api")


def json_body() -> dict:
    if not request.is_json:
        raise BadRequest("Send a JSON object with Content-Type: application/json.")
    data = request.get_json()
    if not isinstance(data, dict):
        raise BadRequest("The request body must be a JSON object.")
    return data


def record_search(query: str) -> None:
    if g.user:
        db.session.add(SearchHistory(user_id=g.user.id, query=query))
        db.session.commit()


def alternatives_for(product: dict, mode: str | None = None) -> list[dict]:
    category = detect_category(product["title"])
    if not category or not product.get("price"):
        return []
    effective_mode = "demo" if product.get("provenance") == "demo" else (mode or "live")
    candidates = search_catalog(category, effective_mode)["results"]
    candidates = [candidate for candidate in candidates if candidate["provenance"] == product.get("provenance")]
    return rank_alternatives(product["title"], product["price"], candidates, product["currency"])


@api.get("/display-currency")
def display_currency():
    code = resolve_country()
    name, currency = countries()[code]
    sources = set(request.args.get("from", "USD").upper().split(","))
    if not sources <= {"USD", "GBP"}:
        raise BadRequest("Unsupported listing currency.")
    factors, date = conversion_factors(currency, sources)
    return jsonify(country=code, name=name, currency=currency, date=date, digits=get_currency_precision(currency),
                   factors={key: float(value) for key, value in factors.items()})


@api.get("/health")
def health():
    db.session.execute(select(1))
    return jsonify(status="ok", mode=current_app.config["MODE"], version="1.0.0")


@api.get("/auth/csrf")
def csrf():
    return jsonify(csrf_token=csrf_token())


@api.post("/auth/signup")
def signup():
    user = register_user(json_body())
    establish_session(user)
    return jsonify(user=user.public(), token=issue_token(user), csrf_token=csrf_token()), 201


@api.post("/auth/login")
def login():
    current_app.extensions["login_limiter"].check(request.remote_addr or "local")
    user = authenticate_user(json_body())
    establish_session(user)
    return jsonify(user=user.public(), token=issue_token(user), csrf_token=csrf_token())


@api.post("/auth/logout")
def logout():
    session.clear()
    return jsonify(message="Logged out.")


@api.get("/auth/me")
@login_required
def me():
    return jsonify(g.user.public())


@api.get("/search")
def search():
    query = clean_text(request.args.get("q"), "Search query", 1, 200)
    result = search_catalog(query, request.args.get("mode"))
    record_search(query)
    return jsonify(query=query, **result)


@api.get("/products/trending")
def trending():
    payload = trending_deals(request.args.get("mode"))
    response = jsonify(payload["results"])
    response.headers["X-PriceWise-Source"] = payload["source_mode"]
    return response


@api.get("/products/<product_id>")
def product(product_id):
    return jsonify(serialize_product(get_product(product_id)))


@api.get("/products/<product_id>/history")
def product_history(product_id):
    return jsonify(history_data(get_product(product_id)))


@api.get("/products/price-history")
def named_history():
    name = clean_text(request.args.get("name"), "Product name", 1, 500)
    provenance = "demo" if current_app.config["MODE"] == "demo" else "serpapi"
    product = db.session.scalar(select(Product).where(Product.name == name, Product.provenance == provenance))
    return jsonify(history_data(product) if product else [])


@api.get("/products/alternatives")
def alternatives():
    title = clean_text(request.args.get("title"), "Product name", 1, 500)
    price = float(money(request.args.get("price")))
    currency = request.args.get("currency", "USD").upper()
    mode = request.args.get("mode") or current_app.config["MODE"]
    if mode not in {"demo", "live", "auto"}:
        raise BadRequest("Mode must be demo, live, or auto.")
    category = detect_category(title)
    if not category:
        return jsonify([])
    candidates = search_catalog(category, mode)["results"]
    return jsonify(rank_alternatives(title, price, candidates, currency))


@api.post("/products/find-or-create")
@login_required
def find_or_create():
    data = json_body()
    name = clean_text(data.get("name"), "Product name", 1, 500)
    currency = clean_text(data.get("currency", "USD"), "Currency", 3, 3).upper()
    if not currency.isalpha():
        raise BadRequest("Currency must contain three letters.")
    provenance = "demo" if current_app.config["MODE"] == "demo" else "manual"
    product = db.session.scalar(select(Product).where(Product.identity == identity_for(name, currency, provenance)))
    if product is None:
        product = Product(name=name, identity=identity_for(name, currency, provenance), currency=currency,
                          category=clean_text(data.get("category", "general"), "Category", 1, 80),
                          image=safe_url(data.get("image")), is_demo=provenance == "demo", provenance=provenance)
        db.session.add(product)
        db.session.commit()
    return jsonify(serialize_product(product))


@api.get("/dashboard/wishlist")
@login_required
def wishlist():
    return jsonify(dashboard_data(g.user.id)["wishlist"])


@api.post("/dashboard/wishlist")
@login_required
def save_wishlist():
    product_id = clean_text(json_body().get("productId"), "Product ID", 1, 36)
    item, created = add_wishlist(g.user.id, product_id)
    return jsonify(serialize_wishlist(item)), 201 if created else 200


@api.delete("/dashboard/wishlist/<item_id>")
@login_required
def delete_wishlist(item_id):
    db.session.delete(owned_record(Wishlist, item_id, g.user.id))
    db.session.commit()
    return jsonify(message="Removed from wishlist.")


@api.get("/dashboard/alerts")
@login_required
def alerts():
    return jsonify(dashboard_data(g.user.id)["alerts"])


@api.post("/dashboard/alerts")
@login_required
def save_alert():
    data = json_body()
    product_id = clean_text(data.get("productId"), "Product ID", 1, 36)
    alert, created = set_alert(g.user.id, product_id, data.get("targetPrice"))
    return jsonify(serialize_alert(alert)), 201 if created else 200


@api.delete("/dashboard/alerts/<item_id>")
@login_required
def cancel_alert(item_id):
    alert = owned_record(PriceAlert, item_id, g.user.id)
    alert.status = "cancelled"
    db.session.commit()
    return jsonify(message="Price alert cancelled.")


@api.get("/dashboard/search-history")
@login_required
def search_history():
    return jsonify(dashboard_data(g.user.id)["history"])


@api.delete("/dashboard/search-history")
@login_required
def clear_history():
    db.session.execute(delete(SearchHistory).where(SearchHistory.user_id == g.user.id))
    db.session.commit()
    return jsonify(message="Search history cleared.")


@api.get("/dashboard/notifications")
@login_required
def notifications():
    return jsonify(dashboard_data(g.user.id)["notifications"])


@api.patch("/dashboard/notifications/<item_id>")
@login_required
def read_notification(item_id):
    notification = owned_record(Notification, item_id, g.user.id)
    notification.is_read = True
    db.session.commit()
    return jsonify(message="Notification marked as read.")


@api.post("/dashboard/run-price-tracker")
@login_required
def track():
    return jsonify(run_price_tracker(g.user.id))
