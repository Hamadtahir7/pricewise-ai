import asyncio
import httpx
from sqlalchemy import select

from pricewise.models import db, PriceAlert, Notification, Product
from pricewise.services.catalog import persist_offers
from pricewise.services.notifications import send_price_drop_email
from pricewise.services.tracking import start_scheduler
from conftest import signup


def test_wishlist_duplicate_prevention_removal_and_ownership(app, client, authorized, product):
    added = client.post("/api/dashboard/wishlist", json={"productId": product["id"]}, headers=authorized)
    assert added.status_code == 201
    duplicate = client.post("/api/dashboard/wishlist", json={"productId": product["id"]}, headers=authorized)
    assert duplicate.status_code == 200
    assert len(client.get("/api/dashboard/wishlist").json) == 1
    other = app.test_client()
    other_auth = signup(other, "other@example.test")
    assert other.delete(f"/api/dashboard/wishlist/{added.json['id']}", headers=other_auth).status_code == 404
    assert client.delete(f"/api/dashboard/wishlist/{added.json['id']}", headers=authorized).status_code == 200
    assert client.get("/api/dashboard/wishlist").json == []


def test_demo_tracker_triggers_one_persistent_notification(client, authorized, product):
    saved = client.post("/api/dashboard/alerts", json={"productId": product["id"], "targetPrice": product["price"]}, headers=authorized)
    assert saved.status_code == 201
    before = len(client.get(f"/api/products/{product['id']}/history").json)
    checked = client.post("/api/dashboard/run-price-tracker", headers=authorized)
    assert checked.json["triggered"] == 1
    assert len(client.get(f"/api/products/{product['id']}/history").json) == before + 1
    alert = client.get("/api/dashboard/alerts").json[0]
    assert alert["status"] == "triggered"
    notes = client.get("/api/dashboard/notifications").json
    assert len(notes) == 1 and "Demo/sample" in notes[0]["message"]
    assert notes[0]["email_status"] == "demo_suppressed"
    assert client.post("/api/dashboard/run-price-tracker", headers=authorized).json["triggered"] == 0
    assert client.patch(f"/api/dashboard/notifications/{notes[0]['id']}", headers=authorized).status_code == 200
    assert client.get("/api/dashboard/notifications").json[0]["is_read"]


def test_alert_upsert_and_cancel_does_not_duplicate(client, authorized, product):
    saved = client.post("/api/dashboard/alerts", json={"productId": product["id"], "targetPrice": 1}, headers=authorized)
    assert saved.status_code == 201
    updated = client.post("/api/dashboard/alerts", json={"productId": product["id"], "targetPrice": 2}, headers=authorized)
    assert updated.status_code == 200 and updated.json["id"] == saved.json["id"]
    assert client.delete(f"/api/dashboard/alerts/{saved.json['id']}", headers=authorized).status_code == 200
    assert client.post("/api/dashboard/run-price-tracker", headers=authorized).json["triggered"] == 0


def test_tracker_does_not_check_other_users_alerts(app, client, authorized, product):
    other = app.test_client()
    other_auth = signup(other, "other@example.test")
    other.post("/api/dashboard/alerts", json={"productId": product["id"], "targetPrice": 999}, headers=other_auth)
    assert client.post("/api/dashboard/run-price-tracker", headers=authorized).json["triggered"] == 0
    assert other.get("/api/dashboard/alerts").json[0]["status"] == "active"


def test_tracker_requires_exact_model_and_same_currency(app, client, authorized, monkeypatch):
    with app.app_context():
        product = persist_offers([{"title": "Specific Laptop Model", "price": 500, "source": "Retailer", "currency": "USD", "provenance": "serpapi"}])[0]
        product_id = product.id
        db.session.commit()
    client.post("/api/dashboard/alerts", json={"productId": product_id, "targetPrice": 400}, headers=authorized)
    async def unrelated(*args):
        return [{"title": "Different Laptop Model", "price": 100, "source": "Retailer", "currency": "USD", "provenance": "serpapi"},
                {"title": "Specific Laptop Model", "price": 100, "source": "UK", "currency": "GBP", "provenance": "serpapi"}], []
    monkeypatch.setattr("pricewise.services.providers.fetch_live_offers", unrelated)
    result = client.post("/api/dashboard/run-price-tracker", headers=authorized).json
    assert result["triggered"] == 0 and result["skipped"] == 1
    async def exact(*args):
        return [{"title": "Specific Laptop Model", "price": 399, "source": "Retailer", "currency": "USD", "provenance": "serpapi"}], []
    monkeypatch.setattr("pricewise.services.providers.fetch_live_offers", exact)
    assert client.post("/api/dashboard/run-price-tracker", headers=authorized).json["triggered"] == 1
    assert client.get("/api/dashboard/notifications").json[0]["email_status"] == "disabled"


def test_email_network_failure_is_reported_without_crashing(monkeypatch):
    original = httpx.AsyncClient
    def handler(request):
        raise httpx.ReadTimeout("mail timeout")
    monkeypatch.setattr("pricewise.services.notifications.httpx.AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    result = asyncio.run(send_price_drop_email("student@example.test", "Laptop", 400, 399, "USD", {"RESEND_API_KEY": "test-key", "EMAIL_FROM": "team@example.test"}))
    assert result == "failed"


def test_scheduler_preserves_original_daily_six_am_schedule(app):
    scheduler = start_scheduler(app)
    try:
        job = scheduler.get_job("daily_price_check")
        assert "hour='6'" in str(job.trigger)
        assert job.max_instances == 1
    finally:
        scheduler.shutdown(wait=False)
