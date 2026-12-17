"""SQLite equivalents of all eight original Prisma entities, plus notifications."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, UniqueConstraint, event
from sqlalchemy.engine import Engine
import sqlite3

db = SQLAlchemy()


def new_id() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@event.listens_for(Engine, "connect")
def enforce_sqlite_integrity(connection, _record) -> None:
    if isinstance(connection, sqlite3.Connection):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


class User(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(255))
    google_id = db.Column(db.String(255), unique=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "email": self.email}


class Product(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    identity = db.Column(db.String(64), unique=True, nullable=False)
    name = db.Column(db.String(500), nullable=False)
    category = db.Column(db.String(80), default="general", nullable=False)
    image = db.Column(db.Text)
    specs = db.Column(db.JSON, default=dict)
    currency = db.Column(db.String(3), nullable=False, default="USD")
    is_demo = db.Column(db.Boolean, nullable=False, default=False)
    provenance = db.Column(db.String(40), default="serpapi", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    prices = db.relationship("Price", back_populates="product", cascade="all, delete-orphan")
    price_history = db.relationship("PriceHistory", back_populates="product", cascade="all, delete-orphan", order_by="PriceHistory.recorded_at")


class Store(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    name = db.Column(db.String(200), nullable=False, unique=True)
    logo = db.Column(db.Text)
    base_url = db.Column(db.Text)


class Price(db.Model):
    __table_args__ = (UniqueConstraint("product_id", "store_id"), CheckConstraint("price > 0"))
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    product_id = db.Column(db.String(36), db.ForeignKey("product.id", ondelete="CASCADE"), nullable=False, index=True)
    store_id = db.Column(db.String(36), db.ForeignKey("store.id"), nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)
    shipping_cost = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    delivery_days = db.Column(db.Integer)
    link = db.Column(db.Text)
    fetched_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    product = db.relationship("Product", back_populates="prices")
    store = db.relationship("Store")


class PriceHistory(db.Model):
    __table_args__ = (CheckConstraint("price > 0"), db.Index("ix_history_product_time", "product_id", "recorded_at"))
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    product_id = db.Column(db.String(36), db.ForeignKey("product.id", ondelete="CASCADE"), nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)
    recorded_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    product = db.relationship("Product", back_populates="price_history")


class Wishlist(db.Model):
    __table_args__ = (UniqueConstraint("user_id", "product_id"),)
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.String(36), db.ForeignKey("product.id", ondelete="CASCADE"), nullable=False)
    added_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    product = db.relationship("Product")


class PriceAlert(db.Model):
    __table_args__ = (UniqueConstraint("user_id", "product_id"), CheckConstraint("target_price > 0"), CheckConstraint("status IN ('active', 'triggered', 'cancelled')"))
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.String(36), db.ForeignKey("product.id", ondelete="CASCADE"), nullable=False)
    target_price = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(20), default="active", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    product = db.relationship("Product")
    user = db.relationship("User")


class SearchHistory(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("user.id", ondelete="CASCADE"), index=True)
    query = db.Column(db.String(200), nullable=False)
    searched_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)


class Notification(db.Model):
    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    alert_id = db.Column(db.String(36), db.ForeignKey("price_alert.id"), unique=True, nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    email_status = db.Column(db.String(30), default="disabled", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
