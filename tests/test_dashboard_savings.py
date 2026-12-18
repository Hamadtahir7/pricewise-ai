from decimal import Decimal

import pytest
from bs4 import BeautifulSoup

from pricewise.models import Product, db
from pricewise.services.accounts import savings_by_currency


def test_empty_wishlist_has_next_step(client, authorized):
    page = client.get("/dashboard")
    assert b"Find a product to track" in page.data
    assert b"No saved products yet" in page.data


@pytest.mark.parametrize(("first", "expected"), [
    ("350.00", "Down $70.01"),
    ("279.99", "At or above"),
    ("249.99", "At or above"),
    (None, "Not enough price history"),
])
def test_wishlist_comparison(app, client, authorized, product, first, expected):
    with app.app_context():
        item = db.session.get(Product, product["id"])
        if first is None:
            item.price_history[:] = item.price_history[-1:]
        else:
            item.price_history[0].price = Decimal(first)
        db.session.commit()
    response = client.post("/api/dashboard/wishlist", headers=authorized,
                           json={"productId": product["id"]})
    assert response.status_code == 201
    page = BeautifulSoup(client.get("/dashboard").data, "html.parser")
    assert expected in page.select_one(".saved-card").get_text(" ", strip=True)
    summary = page.select_one(".drop-summary").get_text(" ", strip=True)
    if first == "350.00":
        assert "Sample" in summary and "$70.01" in summary
    elif first is None:
        assert "Waiting for two" in summary
    else:
        assert "No drops" in summary


def test_totals_separate_samples_and_currencies():
    items = [
        {"product": {"currency": currency, "is_demo": demo}, "drop": Decimal(amount)}
        for currency, demo, amount in [
            ("USD", True, "0.20"), ("USD", True, "0.10"),
            ("USD", False, "4"), ("GBP", False, "6"),
        ]
    ]
    assert savings_by_currency(items) == [
        {"currency": "GBP", "sample": False, "amount": Decimal("6")},
        {"currency": "USD", "sample": False, "amount": Decimal("4")},
        {"currency": "USD", "sample": True, "amount": Decimal("0.30")},
    ]
