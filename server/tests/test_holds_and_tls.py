"""Unpaid holds expire, and database TLS is verified by default."""

import ssl
from datetime import datetime, timedelta

import models
from database import build_ssl_context, libpq_url
from tests.test_booking_txn import _seed_user_and_service

SLOT = "2099-05-12T10:00:00"


def _book(client, headers, user, service):
    return client.post("/booking", headers=headers, json={
        "user_id": user.id, "service_id": service.id, "booking_datetime": SLOT,
    })


def _age(db, booking_id, minutes):
    booking = db.get(models.Booking, booking_id)
    booking.created_at = datetime.utcnow() - timedelta(minutes=minutes)
    db.commit()
    return booking


def test_unpaid_hold_expires_and_frees_the_slot(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    first = _book(client, internal_headers, user, service).json()["booking_id"]
    _age(db_session, first, 31)

    second = _book(client, internal_headers, user, service)

    assert second.status_code == 200
    assert db_session.get(models.Booking, first).status == "FAILED"


def test_expired_booking_cannot_start_a_payment(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    booking_id = _book(client, internal_headers, user, service).json()["booking_id"]
    _age(db_session, booking_id, 31)

    resp = client.post("/payment/initiate", json={"booking_id": booking_id}, headers=internal_headers)

    assert resp.status_code == 409


def test_certificates_are_verified_by_default(monkeypatch):
    monkeypatch.delenv("DATABASE_SSL_VERIFY", raising=False)
    monkeypatch.delenv("DATABASE_SSL_CA", raising=False)
    context = build_ssl_context("postgresql://u:p@db.example.com/app")

    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert "sslmode=verify-full" in libpq_url("postgresql://u:p@db.example.com/app?sslmode=require")


def test_tls_opt_outs_are_explicit(monkeypatch):
    assert build_ssl_context("postgresql://localhost/app?sslmode=disable") is None
    monkeypatch.setenv("DATABASE_SSL_VERIFY", "false")
    assert build_ssl_context("postgresql://db/app").verify_mode == ssl.CERT_NONE


def _pay(client, booking):
    from tests.test_payment import _build_response_hash

    form = {
        "status": "success", "txnid": booking.payment_id, "amount": "100.00",
        "productinfo": "Test Hotel", "firstname": "Test", "email": "booker@example.com",
        "udf1": str(booking.id), "key": "test-merchant-key",
    }
    form["hash"] = _build_response_hash(**{k: v for k, v in form.items() if k != "key"})
    return client.post("/payment/callback/success", data=form, follow_redirects=False)


def test_late_payment_never_double_books(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    first = _book(client, internal_headers, user, service).json()["booking_id"]
    stale = _age(db_session, first, 31)
    second = _book(client, internal_headers, user, service).json()["booking_id"]

    resp = _pay(client, stale)

    assert "error=booking_expired" in resp.headers["location"]
    assert db_session.get(models.Booking, first).status == "FAILED"
    assert db_session.get(models.Booking, second).status == "PENDING"
