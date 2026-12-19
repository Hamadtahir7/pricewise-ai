"""Password authentication, user-owned dashboard operations, and serialization."""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from werkzeug.exceptions import BadRequest, Conflict, NotFound, Unauthorized
from werkzeug.security import generate_password_hash, check_password_hash

from pricewise.models import db, User, Product, Wishlist, PriceAlert, SearchHistory, Notification, utcnow
from pricewise.services.catalog import serialize_product
from pricewise.utils import clean_text, valid_email, money


def register_user(data: dict) -> User:
    name = clean_text(data.get("name"), "Name", 2, 100)
    email = valid_email(data.get("email"))
    password = data.get("password")
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise BadRequest("Password must contain 8–128 characters.")
    if db.session.scalar(select(User).where(User.email == email)):
        raise Conflict("This email address is already registered.")
    user = User(name=name, email=email, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    return user


def authenticate_user(data: dict) -> User:
    email = valid_email(data.get("email"))
    password = data.get("password")
    if not isinstance(password, str) or len(password) > 128:
        raise BadRequest("Enter a valid password.")
    user = db.session.scalar(select(User).where(User.email == email))
    if not user or not user.password_hash or not check_password_hash(user.password_hash, password):
        raise Unauthorized("Email or password is incorrect.")
    return user


def get_product(product_id: str) -> Product:
    product = db.session.get(Product, product_id)
    if product is None:
        raise NotFound("Product not found.")
    return product


def add_wishlist(user_id: str, product_id: str) -> tuple[Wishlist, bool]:
    get_product(product_id)
    existing = db.session.scalar(select(Wishlist).where(Wishlist.user_id == user_id, Wishlist.product_id == product_id))
    if existing:
        return existing, False
    item = Wishlist(user_id=user_id, product_id=product_id)
    db.session.add(item)
    db.session.commit()
    return item, True


def set_alert(user_id: str, product_id: str, target_price) -> tuple[PriceAlert, bool]:
    get_product(product_id)
    target = money(target_price, "Target price")
    alert = db.session.scalar(select(PriceAlert).where(PriceAlert.user_id == user_id, PriceAlert.product_id == product_id))
    created = alert is None
    if alert is None:
        alert = PriceAlert(user_id=user_id, product_id=product_id)
        db.session.add(alert)
    else:
        # Re-arming an alert starts a fresh notification cycle.
        old_notification = db.session.scalar(select(Notification).where(Notification.alert_id == alert.id))
        if old_notification:
            db.session.delete(old_notification)
    alert.target_price = target
    alert.status = "active"
    alert.created_at = utcnow()
    db.session.commit()
    return alert, created


def serialize_wishlist(item: Wishlist) -> dict:
    return {"id": item.id, "productId": item.product_id, "product": serialize_product(item.product), "addedAt": item.added_at.isoformat()}


def serialize_alert(alert: PriceAlert) -> dict:
    return {"id": alert.id, "productId": alert.product_id, "product": serialize_product(alert.product), "targetPrice": float(alert.target_price), "status": alert.status, "createdAt": alert.created_at.isoformat()}


def dashboard_item(item: Wishlist) -> dict:
    saved = serialize_wishlist(item)
    history = item.product.price_history
    current = saved["product"]["price"]
    saved["drop"] = None
    if len(history) >= 2 and current is not None:
        saved["drop"] = max(Decimal("0"), history[0].price - Decimal(str(current)))
    return saved


def savings_by_currency(items: list[dict]) -> list[dict]:
    totals = {}
    for item in items:
        if not item["drop"]:
            continue
        product = item["product"]
        key = (product["currency"], product["is_demo"])
        totals[key] = totals.get(key, Decimal("0")) + item["drop"]
    return [
        {"currency": currency, "sample": sample, "amount": amount}
        for (currency, sample), amount in sorted(totals.items())
    ]


def dashboard_data(user_id: str) -> dict:
    wishlist = list(db.session.scalars(select(Wishlist).where(Wishlist.user_id == user_id).order_by(Wishlist.added_at.desc())))
    alerts = list(db.session.scalars(select(PriceAlert).where(PriceAlert.user_id == user_id).order_by(PriceAlert.created_at.desc())))
    history = list(db.session.scalars(select(SearchHistory).where(SearchHistory.user_id == user_id).order_by(SearchHistory.searched_at.desc()).limit(50)))
    notifications = list(db.session.scalars(select(Notification).where(Notification.user_id == user_id).order_by(Notification.created_at.desc()).limit(50)))
    saved = [dashboard_item(item) for item in wishlist]
    return {"wishlist": saved, "alerts": [serialize_alert(item) for item in alerts],
            "history": [{"id": item.id, "query": item.query, "searchedAt": item.searched_at.isoformat()} for item in history],
            "notifications": [{"id": item.id, "message": item.message, "is_read": item.is_read, "createdAt": item.created_at.isoformat(), "created_at": item.created_at.isoformat(), "email_status": item.email_status} for item in notifications],
            "stats": {"wishlist": len(wishlist), "alerts": sum(a.status == "active" for a in alerts), "searches": len(history), "savings": savings_by_currency(saved)}}


def owned_record(model, item_id: str, user_id: str):
    record = db.session.scalar(select(model).where(model.id == item_id, model.user_id == user_id))
    if record is None:
        raise NotFound("Item not found.")
    return record
