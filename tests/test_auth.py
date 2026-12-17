from sqlalchemy import select
from werkzeug.security import check_password_hash
from pricewise.models import db, User
from conftest import csrf_headers, signup


def test_registration_normalizes_email_and_hashes_password(app, client):
    signup(client, "STUDENT@EXAMPLE.TEST")
    with app.app_context():
        user = db.session.scalar(select(User))
        assert user.email == "student@example.test"
        assert user.password_hash != "correct-horse-2026"
        assert check_password_hash(user.password_hash, "correct-horse-2026")
    assert client.get("/api/auth/me").json["email"] == "student@example.test"


def test_duplicate_registration_is_conflict(client, authorized):
    response = client.post("/api/auth/signup", json={"name": "Another Student", "email": "STUDENT@example.test", "password": "password123"}, headers=csrf_headers(client))
    assert response.status_code == 409


def test_login_logout_and_invalid_credentials(client, authorized):
    assert client.post("/api/auth/logout", headers=authorized).status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    wrong = client.post("/api/auth/login", json={"email": "student@example.test", "password": "wrong"}, headers=csrf_headers(client))
    assert wrong.status_code == 401
    correct = client.post("/api/auth/login", json={"email": "student@example.test", "password": "correct-horse-2026"}, headers=csrf_headers(client))
    assert correct.status_code == 200
    assert "password" not in str(correct.json)


def test_cross_site_mutations_require_csrf(client):
    assert client.post("/api/auth/signup", json={}).status_code == 400
    assert client.post("/signup", data={}).status_code == 400
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 400


def test_bearer_token_works_without_cookie_and_invalid_token_rejected(app, client, authorized):
    fresh = app.test_client()
    assert fresh.get("/api/auth/me", headers=authorized).status_code == 200
    assert fresh.get("/api/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_login_rate_limit(client):
    for _ in range(10):
        assert client.post("/api/auth/login", json={"email": "unknown@example.test", "password": "badpass"}, headers=csrf_headers(client)).status_code == 401
    assert client.post("/api/auth/login", json={"email": "unknown@example.test", "password": "badpass"}, headers=csrf_headers(client)).status_code == 429


def test_html_registration_and_safe_login_redirect(client):
    token = client.get("/api/auth/csrf").json["csrf_token"]
    created = client.post("/signup", data={"name": "Web Student", "email": "web@example.test", "password": "password123", "csrf_token": token})
    assert created.status_code == 302
    client.post("/logout", headers=csrf_headers(client))
    logged_in = client.post("/login", data={"email": "web@example.test", "password": "password123", "next": "//evil.test", "csrf_token": client.get("/api/auth/csrf").json["csrf_token"]})
    assert logged_in.location == "/dashboard"


def test_google_unconfigured_offers_email_alternative(client):
    response = client.get("/api/auth/google", follow_redirects=True)
    assert response.status_code == 200
    assert b"not configured" in response.data


def test_google_verified_identity_can_sign_in(app, client):
    class FakeGoogle:
        def authorize_access_token(self):
            return {"userinfo": {"email_verified": True, "sub": "google-user-123", "email": "google@example.test", "name": "Google Student"}}
    app.extensions["google_oauth"] = FakeGoogle()
    assert client.get("/api/auth/google/callback").location == "/dashboard"
    assert client.get("/api/auth/me").json["email"] == "google@example.test"


def test_google_rejects_unverified_identity(app, client):
    class FakeGoogle:
        def authorize_access_token(self):
            return {"userinfo": {"email_verified": False, "sub": "bad", "email": "unverified@example.test"}}
    app.extensions["google_oauth"] = FakeGoogle()
    assert client.get("/api/auth/google/callback").status_code == 401
