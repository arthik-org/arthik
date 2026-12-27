"""One guest's journey through the public API: sign up, book, pay, check the booking.

PayU is never contacted: the callback is signed here with the dummy test salt.
"""

import hashlib
import os

import models


def _signed_callback(payload: dict, status: str) -> dict:
    """What PayU would post back for a payment request we signed."""
    fields = [
        os.environ["PAYU_MERCHANT_SALT"], status, *[""] * 9,
        payload["udf1"], payload["email"], payload["firstname"],
        payload["productinfo"], payload["amount"], payload["txnid"], payload["key"],
    ]
    echoed = {k: payload[k] for k in ("key", "txnid", "amount", "productinfo", "firstname", "email", "udf1")}
    return {**echoed, "status": status, "hash": hashlib.sha512("|".join(fields).encode()).hexdigest()}


def _hotel(db) -> int:
    provider = models.LocalProvider(name="Journey Prov", city="Hyderabad")
    db.add(provider)
    db.flush()
    service = models.Service(
        provider_id=provider.id, name="Journey Hotel", type="HOTEL", price=2500.0,
        is_available=True, location="Hyderabad", rating=4.2,
    )
    db.add(service)
    db.commit()
    return service.id


def test_sign_up_book_and_pay(client, db_session, internal_headers, tmp_path, monkeypatch):
    monkeypatch.setenv("PDF_TEMP_PATH", str(tmp_path))
    hotel_id = _hotel(db_session)

    signup = {
        "username": "journey", "email": "journey@example.com", "first_name": "Test",
        "last_name": "Guest", "password": "not-a-real-password",
    }
    assert client.post("/auth/", json=signup).status_code == 201
    login = client.post("/auth/token", data={"username": "journey", "password": signup["password"]})
    assert login.status_code == 200
    assert login.json()["access_token"]
    user_id = db_session.query(models.Users).filter_by(username="journey").one().id

    request = {"user_id": user_id, "service_id": hotel_id, "booking_datetime": "2099-06-01T12:00:00"}
    created = client.post("/booking", json=request, headers=internal_headers)
    assert created.status_code == 200
    booking_id = created.json()["booking_id"]
    payload = created.json()["payu_payload"]
    assert payload["amount"] == "2500.00"

    # The slot is held while payment is pending.
    assert client.post("/booking", json=request, headers=internal_headers).status_code == 400

    paid = client.post(
        "/payment/callback/success", data=_signed_callback(payload, "success"), follow_redirects=False
    )
    assert paid.status_code == 303
    assert "/payment/success" in paid.headers["location"]

    booking = client.get(f"/booking/{booking_id}", headers=internal_headers).json()
    assert booking["status"] == "CONFIRMED"
    invoice = client.get(f"/booking/{booking_id}/download", headers=internal_headers)
    assert invoice.status_code == 200
    assert invoice.content.startswith(b"%PDF")


def test_a_failed_payment_frees_the_slot(client, db_session, internal_headers):
    hotel_id = _hotel(db_session)
    signup = {
        "username": "retry", "email": "retry@example.com", "first_name": "Test",
        "last_name": "Guest", "password": "not-a-real-password",
    }
    assert client.post("/auth/", json=signup).status_code == 201
    user_id = db_session.query(models.Users).filter_by(username="retry").one().id
    request = {"user_id": user_id, "service_id": hotel_id, "booking_datetime": "2099-06-02T12:00:00"}

    first = client.post("/booking", json=request, headers=internal_headers).json()
    client.post(
        "/payment/callback/failure",
        data=_signed_callback(first["payu_payload"], "failure"),
        follow_redirects=False,
    )
    status = client.get(f"/booking/{first['booking_id']}", headers=internal_headers).json()["status"]
    assert status == "FAILED"
    assert client.post("/booking", json=request, headers=internal_headers).status_code == 200
