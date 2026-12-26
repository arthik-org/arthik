"""PayU hash verification and payment callback / webhook handling (mocked, no network)."""

import hashlib
import os
from datetime import datetime
from unittest.mock import patch

import models
from routers.payment import verify_payu_hash

SALT = os.environ.get("PAYU_MERCHANT_SALT", "test-merchant-salt")
KEY = os.environ.get("PAYU_MERCHANT_KEY", "test-merchant-key")


def _build_response_hash(
    *,
    status: str,
    txnid: str,
    amount: str,
    productinfo: str,
    firstname: str,
    email: str,
    udf1: str,
    key: str = KEY,
    salt: str = SALT,
) -> str:
    # Same reversed sequence used by verify_payu_hash
    hash_vars_seq = [
        salt,
        status,
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        udf1,
        email,
        firstname,
        productinfo,
        amount,
        txnid,
        key,
    ]
    return hashlib.sha512("|".join(hash_vars_seq).encode()).hexdigest()


def test_verify_payu_hash_accepts_valid_hash():
    form = {
        "status": "success",
        "txnid": "TXN_1_123",
        "amount": "100.00",
        "productinfo": "Test Hotel",
        "firstname": "Guest",
        "email": "guest@example.com",
        "udf1": "42",
        "key": KEY,
    }
    form["hash"] = _build_response_hash(**{k: form[k] for k in (
        "status", "txnid", "amount", "productinfo", "firstname", "email", "udf1"
    )})
    assert verify_payu_hash(form, SALT) is True


def test_verify_payu_hash_rejects_tampered_hash():
    form = {
        "status": "success",
        "txnid": "TXN_1_123",
        "amount": "100.00",
        "productinfo": "Test Hotel",
        "firstname": "Guest",
        "email": "guest@example.com",
        "udf1": "42",
        "key": KEY,
        "hash": "deadbeef" * 8,
    }
    assert verify_payu_hash(form, SALT) is False


def _seed_pending_booking(db):
    user = models.Users(
        email="payer@example.com",
        username="payer",
        first_name="Payer",
        hashed_password="pw",
        role="guest",
    )
    db.add(user)
    db.flush()
    provider = models.LocalProvider(name="Prov", city="Delhi")
    db.add(provider)
    db.flush()
    service = models.Service(
        provider_id=provider.id,
        name="Pay Hotel",
        type="HOTEL",
        price=250.0,
        is_available=True,
        location="Delhi",
        rating=4.0,
    )
    db.add(service)
    db.flush()
    booking = models.Booking(
        user_id=user.id,
        service_id=service.id,
        status="PENDING",
        booking_datetime=datetime(2026, 7, 1, 14, 0, 0),
        amount=250.0,
        payment_id="TXN_pending_1",
    )
    db.add(booking)
    db.commit()
    return booking, user


def test_success_callback_confirms_booking(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    amount = f"{booking.amount:.2f}"
    form = {
        "status": "success",
        "txnid": booking.payment_id,
        "amount": amount,
        "productinfo": "Pay Hotel",
        "firstname": user.first_name,
        "email": user.email,
        "udf1": str(booking.id),
        "key": KEY,
    }
    form["hash"] = _build_response_hash(
        status=form["status"],
        txnid=form["txnid"],
        amount=form["amount"],
        productinfo=form["productinfo"],
        firstname=form["firstname"],
        email=form["email"],
        udf1=form["udf1"],
    )

    with patch("routers.payment.generate_invoice_pdf") as mock_pdf:
        mock_pdf.return_value = None
        resp = client.post(
            "/payment/callback/success",
            data=form,
            follow_redirects=False,
        )

    assert resp.status_code == 303
    assert "/payment/success" in resp.headers["location"]
    db_session.refresh(booking)
    assert booking.status == "CONFIRMED"


def test_success_callback_rejects_bad_hash(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = {
        "status": "success",
        "txnid": booking.payment_id,
        "amount": "250.00",
        "productinfo": "Pay Hotel",
        "firstname": user.first_name,
        "email": user.email,
        "udf1": str(booking.id),
        "key": KEY,
        "hash": "0" * 128,
    }
    resp = client.post(
        "/payment/callback/success",
        data=form,
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "hash_mismatch" in resp.headers["location"] or "failure" in resp.headers["location"]
    db_session.refresh(booking)
    assert booking.status == "PENDING"


def _failure_form(booking, user, **overrides):
    form = {
        "status": "failure",
        "txnid": booking.payment_id,
        "amount": f"{booking.amount:.2f}",
        "productinfo": "Pay Hotel",
        "firstname": user.first_name,
        "email": user.email,
        "udf1": str(booking.id),
        "key": KEY,
        "error_Message": "User cancelled",
    }
    form["hash"] = _build_response_hash(
        status=form["status"], txnid=form["txnid"], amount=form["amount"],
        productinfo=form["productinfo"], firstname=form["firstname"],
        email=form["email"], udf1=form["udf1"],
    )
    form.update(overrides)
    return form


def test_failure_callback_marks_booking_failed(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    resp = client.post("/payment/callback/failure", data=_failure_form(booking, user), follow_redirects=False)
    assert resp.status_code == 303
    assert "/payment/failure" in resp.headers["location"]
    db_session.refresh(booking)
    assert booking.status == "FAILED"


def test_failure_callback_unsigned_is_ignored(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = _failure_form(booking, user, hash="0" * 128)
    resp = client.post("/payment/callback/failure", data=form, follow_redirects=False)
    assert resp.status_code == 303
    db_session.refresh(booking)
    assert booking.status == "PENDING"


def test_failure_callback_cannot_downgrade_confirmed_booking(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    booking.status = "CONFIRMED"
    db_session.commit()
    client.post("/payment/callback/failure", data=_failure_form(booking, user), follow_redirects=False)
    db_session.refresh(booking)
    assert booking.status == "CONFIRMED"


def _success_form(booking, user, **overrides):
    form = {
        "status": "success",
        "txnid": booking.payment_id,
        "amount": f"{booking.amount:.2f}",
        "productinfo": "Pay Hotel",
        "firstname": user.first_name,
        "email": user.email,
        "udf1": str(booking.id),
        "key": KEY,
    }
    form.update(overrides)
    form["hash"] = _build_response_hash(
        status=form["status"], txnid=form["txnid"], amount=form["amount"],
        productinfo=form["productinfo"], firstname=form["firstname"],
        email=form["email"], udf1=form["udf1"],
    )
    return form


def test_success_callback_rejects_underpaid_amount(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = _success_form(booking, user, amount="1.00")  # validly signed, but not the booking amount
    resp = client.post("/payment/callback/success", data=form, follow_redirects=False)
    assert "amount_mismatch" in resp.headers["location"]
    db_session.refresh(booking)
    assert booking.status == "PENDING"


def test_success_callback_rejects_txnid_mismatch(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = _success_form(booking, user, txnid="TXN_other")
    resp = client.post("/payment/callback/success", data=form, follow_redirects=False)
    assert "txn_mismatch" in resp.headers["location"]
    db_session.refresh(booking)
    assert booking.status == "PENDING"


def test_success_callback_rejects_non_numeric_order_id(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = _success_form(booking, user, udf1="abc")
    resp = client.post("/payment/callback/success", data=form, follow_redirects=False)
    assert "invalid_order_id" in resp.headers["location"]


def test_success_callback_is_idempotent(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = _success_form(booking, user)
    with patch("routers.payment.generate_invoice_pdf") as mock_pdf:
        for _ in range(2):
            resp = client.post("/payment/callback/success", data=form, follow_redirects=False)
            assert "/payment/success" in resp.headers["location"]
    assert mock_pdf.call_count == 1
    db_session.refresh(booking)
    assert booking.status == "CONFIRMED"


def test_callback_redirect_escapes_txnid(client):
    resp = client.post(
        "/payment/callback/success",
        data={"txnid": "x&error=pwned#", "status": "success", "hash": "bad"},
        follow_redirects=False,
    )
    assert "x%26error%3Dpwned%23" in resp.headers["location"]


def test_initiate_payment_uses_the_stored_booking(client, db_session, internal_headers):
    booking, _ = _seed_pending_booking(db_session)
    resp = client.post("/payment/initiate", json={"booking_id": booking.id, "amount": 1}, headers=internal_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["key"] == KEY
    assert body["hash"]
    assert body["amount"] == "250.00"
    assert body["txnid"] == booking.payment_id


def test_initiate_payment_needs_a_pending_booking(client, db_session, internal_headers):
    assert client.post("/payment/initiate", json={"booking_id": 9999}, headers=internal_headers).status_code == 404
    booking, _ = _seed_pending_booking(db_session)
    booking.status = "CONFIRMED"
    db_session.commit()
    assert client.post("/payment/initiate", json={"booking_id": booking.id}, headers=internal_headers).status_code == 409


def test_initiate_payment_needs_configuration(client, db_session, internal_headers, monkeypatch):
    booking, _ = _seed_pending_booking(db_session)
    monkeypatch.delenv("PAYU_MERCHANT_SALT")
    resp = client.post("/payment/initiate", json={"booking_id": booking.id}, headers=internal_headers)
    assert resp.status_code == 503


def test_initiate_payment_requires_internal_key(client):
    resp = client.post("/payment/initiate", json={"booking_id": 1})
    assert resp.status_code in (401, 422)


def test_signed_callback_for_unknown_booking_is_not_success(client, db_session):
    booking, user = _seed_pending_booking(db_session)
    form = _success_form(booking, user, udf1="999905")
    resp = client.post("/payment/callback/success", data=form, follow_redirects=False)
    assert "unknown_booking" in resp.headers["location"]
