import pytest
from sqlalchemy import select
from pricewise.models import db, Product, Price, PriceHistory, SearchHistory, User
from pricewise.services.catalog import persist_offers, serialize_product
from pricewise import create_app
from conftest import csrf_headers, signup


@pytest.mark.parametrize("path", ["/", "/login", "/login?tab=signup", "/features", "/how-it-works", "/pricing", "/about", "/privacy", "/terms", "/contact", "/search?q=headphones"])
def test_public_pages_render_with_local_assets(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert b"PriceWise" in response.data
    assert b"/static/css/app.css" in response.data
    assert b"/static/js/app.js" in response.data


@pytest.mark.parametrize("path", ["/static/js/app.js", "/static/images/headphones.svg", "/static/images/product.svg", "/static/images/logo.png", "/static/favicon.ico"])
def test_offline_assets_are_bundled(client, path):
    assert client.get(path).status_code == 200


def test_search_products_have_persistent_ids_comparison_and_history(client):
    first = client.get("/api/search?q=Sony+headphones").json
    second = client.get("/api/search?q=Sony+headphones").json
    assert first["source_mode"] == "demo"
    product = next(p for p in first["results"] if p["name"].startswith("Sony"))
    assert product["is_demo"] and len(product["offers"]) == 3
    assert product["price"] == min(offer["price"] for offer in product["offers"])
    assert len(product["history"]) == 7
    assert product["id"] in [p["id"] for p in second["results"]]
    assert client.get(f"/products/{product['id']}").status_code == 200
    assert client.get(f"/api/products/{product['id']}/history").json == product["history"]


def test_cheaper_alternatives_use_original_similarity_algorithm(client, product):
    response = client.get("/api/products/alternatives", query_string={"title": product["title"], "price": product["price"]})
    assert response.status_code == 200
    assert response.json
    assert all(0 < p["price"] < product["price"] and p["savings"] > 0 and p["similarity"] > 5 for p in response.json)


def test_search_history_belongs_to_signed_in_user(app, client, authorized):
    client.get("/api/search?q=student+laptop")
    assert client.get("/api/dashboard/search-history").json[0]["query"] == "student laptop"
    other = app.test_client()
    other_headers = signup(other, "other@example.test")
    assert other.get("/api/dashboard/search-history", headers=other_headers).json == []
    assert other.get("/api/dashboard/wishlist").json == []


def test_filters_sort_and_no_results(client):
    page = client.get("/search?q=headphones&sort=price_desc&store=Sample+Store+B&max_price=100")
    assert page.status_code == 200
    assert b"JBL Tune" in page.data
    assert b"Sony WH-1000XM5" not in page.data
    assert b"No products found" in client.get("/search?q=zzzznonexistent").data


def test_live_mode_does_not_silently_return_demo_data(app, client, monkeypatch):
    async def unavailable(*args):
        return [], ["Provider unavailable."]
    monkeypatch.setattr("pricewise.services.providers.fetch_live_offers", unavailable)
    live = client.get("/api/search?q=headphones&mode=live").json
    assert live["results"] == [] and live["source_mode"] == "live"
    auto = client.get("/api/search?q=headphones&mode=auto").json
    assert auto["results"] and auto["source_mode"] == "demo"
    assert "offline demo" in auto["notice"]


def test_live_pipeline_persists_only_normalized_matching_models(app, client, monkeypatch):
    async def offers(*args):
        return [{"title": "Actual Model One Laptop", "price": 299, "source": "Test Retailer", "currency": "USD", "link": "https://example.test/laptop", "is_demo": False, "provenance": "serpapi"}], []
    monkeypatch.setattr("pricewise.services.providers.fetch_live_offers", offers)
    payload = client.get("/api/search?q=laptop&mode=live").json
    assert payload["source_mode"] == "live"
    product = payload["results"][0]
    assert product["price"] == 299 and not product["is_demo"]
    assert client.get(f"/api/products/{product['id']}").json["name"] == "Actual Model One Laptop"


def test_scraped_sandbox_prices_are_explicitly_labelled(client, monkeypatch):
    async def offers(*args):
        return [{"title": "Sandbox Laptop", "price": 299, "source": "Scraped Sandbox", "currency": "USD", "is_demo": True, "provenance": "scraped_sandbox"}], []
    monkeypatch.setattr("pricewise.services.providers.fetch_live_offers", offers)
    payload = client.get("/api/search?q=laptop&mode=live").json
    assert payload["source_mode"] == "scraped_sandbox" and "sample" in payload["notice"]


def test_database_persistence_and_seed_idempotence(app, client, authorized):
    with app.app_context():
        initial = db.session.query(Product).count()
    second = create_app({"TESTING": True, "DATA_DIR": app.config["DATA_DIR"], "SECRET_KEY": app.secret_key, "MODE": "demo", "SCHEDULER_ENABLED": False})
    with second.app_context():
        assert db.session.query(Product).count() == initial
        assert db.session.scalar(select(User).where(User.email == "student@example.test"))
        assert db.session.execute(db.text("PRAGMA foreign_keys")).scalar() == 1
        db.session.remove()
        db.engine.dispose()


def test_refresh_removes_stale_offers_and_separates_currencies(app):
    with app.app_context():
        offers = [{"title": "Laptop Identity", "price": amount, "source": store, "currency": currency, "provenance": "serpapi"} for amount, store, currency in [(100, "Old", "USD"), (200, "New", "USD"), (80, "UK", "GBP")]]
        products = persist_offers(offers)
        assert len(products) == 2
        db.session.commit()
        product = persist_offers([{**offers[1], "price": 190}])[0]
        db.session.commit()
        assert serialize_product(product)["price"] == 190
        assert len(product.prices) == 1
        assert float(product.price_history[-1].price) == 190


def test_security_headers_and_api_errors(client):
    response = client.get("/api/not-found")
    assert response.status_code == 404
    assert response.json["error"]["code"] == "not_found"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert client.get("/dashboard").status_code == 302
    assert client.get("/api/dashboard/wishlist").status_code == 401


def test_live_trending_preserves_four_original_categories_concurrently(app, client):
    import httpx
    requests = []
    def handler(request):
        query = request.url.params["q"]
        requests.append(query)
        return httpx.Response(200, json={"shopping_results": [
            {"title": query + " Premium", "extracted_price": 100, "price": "$100", "source": "A"},
            {"title": query + " Value", "extracted_price": 50, "price": "$50", "source": "B"}]})
    app.config.update(SERPAPI_KEY="fixture-only", HTTPX_TRANSPORT=httpx.MockTransport(handler))
    response = client.get("/api/products/trending?mode=live")
    assert response.status_code == 200
    assert set(requests) == {"wireless noise cancelling headphones", "smart watch", "laptop", "coffee maker"}
    assert len(response.json) == 4
    assert all(product["price"] == 50 and not product["is_demo"] for product in response.json)


def test_google_integration_can_initialize_when_configured(app):
    configured = create_app({"TESTING": True, "DATA_DIR": app.config["DATA_DIR"], "SECRET_KEY": app.secret_key,
                             "SCHEDULER_ENABLED": False, "GOOGLE_CLIENT_ID": "test-client", "GOOGLE_CLIENT_SECRET": "test-secret"})
    assert configured.extensions["google_oauth"] is not None
    with configured.app_context():
        db.session.remove()
        db.engine.dispose()
