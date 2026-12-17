import pytest
from conftest import csrf_headers


@pytest.mark.parametrize("body", [
    {}, {"name": "A", "email": "bad", "password": "short"},
    {"name": "Student", "email": "bad", "password": "password123"},
    {"name": "Student", "email": "a@example.test", "password": "short"},
    {"name": {"invalid": True}, "email": "a@example.test", "password": "password123"},
    {"name": "Student", "email": "a@example.test", "password": 12345678},
])
def test_registration_validation(client, body):
    response = client.post("/api/auth/signup", json=body, headers=csrf_headers(client))
    assert response.status_code == 400
    assert response.json["error"]["message"]


@pytest.mark.parametrize("path", ["/api/search", "/api/search?q=", "/api/search?q=" + "x" * 201,
                                  "/api/search?q=laptop&mode=invalid", "/search?q=laptop&max_price=nan", "/search?q=laptop&sort=wrong"])
def test_search_validation(client, path):
    assert client.get(path).status_code == 400


@pytest.mark.parametrize("amount", [0, -1, "NaN", "Infinity", True, [], "nonsense", 0.001])
def test_alert_price_validation(client, authorized, product, amount):
    response = client.post("/api/dashboard/alerts", json={"productId": product["id"], "targetPrice": amount}, headers=authorized)
    assert response.status_code == 400


def test_json_object_and_product_validation(client, authorized):
    assert client.post("/api/dashboard/wishlist", json=[], headers=authorized).status_code == 400
    assert client.post("/api/dashboard/wishlist", data="no json", headers=authorized).status_code == 400
    assert client.post("/api/dashboard/wishlist", json={"productId": "missing"}, headers=authorized).status_code == 404
    assert client.post("/api/auth/login", data="{invalid", content_type="application/json", headers=csrf_headers(client)).status_code == 400
