"""Track only the saved product identity, currency, and provenance; avoid false alerts."""
from __future__ import annotations

import asyncio
import logging
import threading
from decimal import Decimal

from flask import current_app
from sqlalchemy import select, update

from pricewise.models import db, Product, PriceHistory, Wishlist, PriceAlert, Notification
from pricewise.services.catalog import identity_for, persist_offers
from pricewise.services.notifications import send_price_drop_email

logger = logging.getLogger(__name__)
_tracking_lock = threading.Lock()


async def fetch_tracked_products(products: list[dict], config: dict) -> list:
    from pricewise.services.providers import fetch_live_offers
    semaphore = asyncio.Semaphore(3)

    async def fetch(product):
        async with semaphore:
            return product["id"], await fetch_live_offers(product["name"], config)
    return await asyncio.gather(*(fetch(p) for p in products), return_exceptions=True)


def run_price_tracker(user_id: str | None = None) -> dict:
    if not _tracking_lock.acquire(blocking=False):
        return {"checked": 0, "triggered": 0, "skipped": 0, "message": "A price check is already running."}
    try:
        return _track_prices(user_id)
    finally:
        _tracking_lock.release()


def _track_prices(user_id: str | None) -> dict:
    wish_query = select(Wishlist.product_id)
    alert_query = select(PriceAlert.product_id).where(PriceAlert.status == "active")
    if user_id:
        wish_query = wish_query.where(Wishlist.user_id == user_id)
        alert_query = alert_query.where(PriceAlert.user_id == user_id)
    product_ids = set(db.session.scalars(wish_query)) | set(db.session.scalars(alert_query))
    products = list(db.session.scalars(select(Product).where(Product.id.in_(product_ids)))) if product_ids else []
    config = dict(current_app.config)
    network_products = [{"id": p.id, "name": p.name} for p in products if p.provenance != "demo"]
    fetched = asyncio.run(fetch_tracked_products(network_products, config)) if network_products else []
    fetched_by_id = {row[0]: row[1] for row in fetched if not isinstance(row, BaseException)}
    checked = triggered = skipped = 0
    pending_emails = []
    for product in products:
        try:
            if product.provenance == "demo":
                # Honest offline demonstration: repeat existing sample, never invent a live drop.
                prices = [p.price for p in product.prices]
                if not prices:
                    skipped += 1
                    continue
                current = min(prices)
                db.session.add(PriceHistory(product_id=product.id, price=current))
            else:
                offers, _errors = fetched_by_id.get(product.id, ([], []))
                exact = [o for o in offers if identity_for(o.get("title", ""), o.get("currency", "USD"), o.get("provenance", "serpapi")) == product.identity]
                if not exact:
                    skipped += 1
                    continue
                persist_offers(exact)
                current = min(Decimal(str(o["price"])) for o in exact)
            checked += 1
            alerts_query = select(PriceAlert).where(PriceAlert.product_id == product.id, PriceAlert.status == "active")
            if user_id:
                alerts_query = alerts_query.where(PriceAlert.user_id == user_id)
            for alert in db.session.scalars(alerts_query):
                if current > alert.target_price:
                    continue
                changed = db.session.execute(update(PriceAlert).where(PriceAlert.id == alert.id, PriceAlert.status == "active").values(status="triggered"))
                if not changed.rowcount:
                    continue
                prefix = "Demo/sample alert: " if product.is_demo else "Price drop: "
                notification = Notification(user_id=alert.user_id, alert_id=alert.id,
                    message=f"{prefix}{product.name} is {product.currency} {current:.2f}, meeting your target of {product.currency} {alert.target_price:.2f}.",
                    email_status="demo_suppressed" if product.is_demo else "disabled")
                db.session.add(notification)
                db.session.flush()
                if not product.is_demo:
                    pending_emails.append((notification.id, alert.user.email, product.name, float(alert.target_price), float(current), product.currency))
                triggered += 1
            db.session.commit()
        except Exception:
            db.session.rollback()
            skipped += 1
            logger.exception("Could not complete a tracked product check")
    if pending_emails:
        async def deliver():
            return await asyncio.gather(*(send_price_drop_email(email, name, target, price, currency, config) for _, email, name, target, price, currency in pending_emails))
        for item, status in zip(pending_emails, asyncio.run(deliver())):
            notification = db.session.get(Notification, item[0])
            notification.email_status = status
        db.session.commit()
    return {"checked": checked, "triggered": triggered, "skipped": skipped, "message": f"Checked {checked} products; {triggered} alerts triggered; {skipped} unavailable."}


def start_scheduler(app):
    from apscheduler.schedulers.background import BackgroundScheduler
    scheduler = BackgroundScheduler(daemon=True)

    def scheduled_check():
        with app.app_context():
            run_price_tracker()
    scheduler.add_job(scheduled_check, "cron", hour=6, minute=0, id="daily_price_check", max_instances=1, coalesce=True)
    scheduler.start()
    app.extensions["scheduler"] = scheduler
    return scheduler
