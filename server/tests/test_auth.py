"""Registration, login, JWT-protected user endpoints and internal-key guard."""

import jwt
import pytest

import models
from routers.auth import ALGORITHM, SECRET_KEY, create_access_token

NEW_USER = {
    "username": "ada",
    "email": "ada@example.com",
    "first_name": "Ada",
    "last_name": "Lovelace",
    "password": "test-password",
    "role": "guest",
}


def _register_and_login(client, **overrides):
    body = {**NEW_USER, **overrides}
    assert client.post("/auth/", json=body).status_code == 201
    resp = client.post("/auth/token", data={"username": body["username"], "password": body["password"]})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_register_login_and_profile_hides_password_hash(client):
    headers = _register_and_login(client)
    resp = client.get("/user/", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "ada@example.com"
    assert "hashed_password" not in body


def test_register_rejects_admin_role(client, db_session):
    resp = client.post("/auth/", json={**NEW_USER, "role": "admin"})
    assert resp.status_code == 400
    assert db_session.query(models.Users).count() == 0


def test_register_rejects_short_password(client):
    assert client.post("/auth/", json={**NEW_USER, "password": "123"}).status_code == 422


def test_register_rejects_duplicate(client):
    client.post("/auth/", json=NEW_USER)
    assert client.post("/auth/", json=NEW_USER).status_code == 400


def test_login_wrong_password(client):
    client.post("/auth/", json=NEW_USER)
    resp = client.post("/auth/token", data={"username": "ada", "password": "nope-nope"})
    assert resp.status_code == 401


def test_login_unknown_user_and_passwordless_account(client, db_session):
    assert client.post("/auth/token", data={"username": "ghost", "password": "x"}).status_code == 401
    db_session.add(models.Users(email="g@example.com", username="g", hashed_password=None, role="guest"))
    db_session.commit()
    assert client.post("/auth/token", data={"username": "g", "password": "x"}).status_code == 401


def test_protected_route_requires_valid_token(client):
    assert client.get("/user/").status_code == 401
    assert client.get("/user/", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_expired_token_rejected(client):
    from datetime import timedelta

    client.post("/auth/", json=NEW_USER)
    token = create_access_token("ada", "whatever", "guest", timedelta(minutes=-5))
    assert client.get("/user/", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_with_none_algorithm_rejected(client):
    token = jwt.encode({"sub": "ada", "id": "x"}, key=None, algorithm="none")
    assert client.get("/user/", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_other_secret_rejected(client):
    token = jwt.encode({"sub": "ada", "id": "x"}, "another-secret-another-secret-123", algorithm=ALGORITHM)
    assert SECRET_KEY != "another-secret-another-secret-123"
    assert client.get("/user/", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_change_password_flow(client):
    headers = _register_and_login(client)
    bad = client.put("/user/password", headers=headers, json={"password": "wrong", "new_password": "brand-new-1"})
    assert bad.status_code == 401
    ok = client.put("/user/password", headers=headers, json={"password": "test-password", "new_password": "brand-new-1"})
    assert ok.status_code == 204
    assert client.post("/auth/token", data={"username": "ada", "password": "brand-new-1"}).status_code == 200


def test_user_bookings_empty(client):
    headers = _register_and_login(client)
    resp = client.get("/user/bookings", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Key": "wrong"}])
def test_internal_endpoints_reject_missing_or_wrong_key(client, headers):
    resp = client.get("/booking/1", headers=headers)
    assert resp.status_code in (401, 422)


def test_internal_endpoints_fail_closed_without_configured_key(client, monkeypatch):
    monkeypatch.delenv("INTERNAL_API_KEY")
    assert client.get("/booking/1", headers={"X-Internal-Key": ""}).status_code == 401
    assert client.get("/booking/1", headers={"X-Internal-Key": "anything"}).status_code == 401


def test_google_login_url_is_encoded(client, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("APP_URL", "https://app.example.com")
    url = client.get("/auth/google/login").json()["url"]
    assert "client_id=cid" in url
    assert "redirect_uri=https%3A%2F%2Fapp.example.com%2Fauth%2Fgoogle%2Fcallback" in url
    assert "scope=email%20profile" in url


def test_google_callback_creates_user_with_mocked_google(client, db_session, monkeypatch):
    from unittest.mock import MagicMock, patch

    token_resp = MagicMock(ok=True)
    token_resp.json.return_value = {"access_token": "g-token"}
    info_resp = MagicMock(ok=True)
    info_resp.json.return_value = {"email": "new@example.com", "verified_email": True, "given_name": "New", "family_name": "User"}
    with patch("routers.auth.requests.post", return_value=token_resp), \
         patch("routers.auth.requests.get", return_value=info_resp):
        resp = client.post("/auth/google/callback", json={"code": "abc"})
    assert resp.status_code == 200
    assert resp.json()["token_type"] == "bearer"
    assert db_session.query(models.Users).filter_by(email="new@example.com").one().role == "guest"


def test_google_callback_requires_code(client):
    assert client.post("/auth/google/callback").status_code == 400


def test_google_callback_token_exchange_failure(client):
    from unittest.mock import MagicMock, patch

    bad = MagicMock(ok=False, text="secret upstream details")
    with patch("routers.auth.requests.post", return_value=bad):
        resp = client.post("/auth/google/callback", json={"code": "abc"})
    assert resp.status_code == 400
    assert "secret upstream details" not in resp.text


def _google_login(client, info):
    from unittest.mock import MagicMock, patch

    token_resp = MagicMock(ok=True)
    token_resp.json.return_value = {"access_token": "g-token"}
    info_resp = MagicMock(ok=True)
    info_resp.json.return_value = info
    with patch("routers.auth.requests.post", return_value=token_resp), \
         patch("routers.auth.requests.get", return_value=info_resp):
        return client.post("/auth/google/callback", json={"code": "abc"})


def test_google_callback_rejects_unverified_email(client, db_session):
    resp = _google_login(client, {"email": "u@example.com", "verified_email": False})
    assert resp.status_code == 400
    assert db_session.query(models.Users).count() == 0


def test_google_callback_username_collision_gets_suffix(client, db_session):
    db_session.add(models.Users(email="other@example.com", username="taken", hashed_password="x", role="guest"))
    db_session.commit()
    resp = _google_login(client, {"email": "taken@example.com", "verified_email": True})
    assert resp.status_code == 200
    created = db_session.query(models.Users).filter_by(email="taken@example.com").one()
    assert created.username.startswith("taken-")
