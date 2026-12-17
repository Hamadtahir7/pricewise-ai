"""Each application test gets an isolated, persistent-on-disk SQLite database."""
import pytest
from pricewise import create_app
from pricewise.models import db


@pytest.fixture
def app(tmp_path):
    application = create_app({"TESTING": True, "DATA_DIR": tmp_path, "MODE": "demo", "SCHEDULER_ENABLED": False,
                              "SECRET_KEY": "test-only-session-key-that-is-not-for-production", "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""})
    yield application
    with application.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def csrf_headers(client):
    token = client.get("/api/auth/csrf").json["csrf_token"]
    return {"X-CSRF-Token": token}


def signup(client, email="student@example.test"):
    response = client.post("/api/auth/signup", json={"name": "Project Student", "email": email, "password": "correct-horse-2026"}, headers=csrf_headers(client))
    assert response.status_code == 201, response.json
    return {"Authorization": "Bearer " + response.json["token"]}


@pytest.fixture
def authorized(client):
    return signup(client)


@pytest.fixture
def product(client):
    products = client.get("/api/search?q=Sony+headphones").json["results"]
    return next(p for p in products if p["name"].startswith("Sony"))
