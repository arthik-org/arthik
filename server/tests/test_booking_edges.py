"""Booking validation edge cases, invoice download and mock-hotel fallback."""

from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError

import models
from tests.test_booking_txn import _seed_user_and_service

SLOT = "2099-09-01T10:00:00"


def _payload(user, service, **kw):
    return {"user_id": user.id, "service_id": service.id, "booking_datetime": SLOT, **kw}


def test_booking_unknown_service(client, db_session, internal_headers):
    user, _ = _seed_user_and_service(db_session)
    resp = client.post("/booking", json={"user_id": user.id, "service_id": 424242, "booking_datetime": SLOT},
                       headers=internal_headers)
    assert resp.status_code == 404


def test_booking_unknown_user(client, db_session, internal_headers):
    _, service = _seed_user_and_service(db_session)
    resp = client.post("/booking", json={"user_id": "nobody", "service_id": service.id, "booking_datetime": SLOT},
                       headers=internal_headers)
    assert resp.status_code == 404


def test_booking_unavailable_service(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    service.is_available = False
    db_session.commit()
    resp = client.post("/booking", json=_payload(user, service), headers=internal_headers)
    assert resp.status_code == 400
    assert db_session.query(models.Booking).count() == 0


def test_booking_invalid_datetime_is_422(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    resp = client.post("/booking", json=_payload(user, service, booking_datetime="not-a-date"),
                       headers=internal_headers)
    assert resp.status_code == 422


def test_cancelled_slot_can_be_rebooked(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    first = client.post("/booking", json=_payload(user, service), headers=internal_headers).json()
    booking = db_session.get(models.Booking, first["booking_id"])
    booking.status = "CANCELLED"
    db_session.commit()
    assert client.post("/booking", json=_payload(user, service), headers=internal_headers).status_code == 200


def test_payu_payload_amount_matches_service_price(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    body = client.post("/booking", json=_payload(user, service), headers=internal_headers).json()
    assert body["payu_payload"]["amount"] == "100.00"
    assert body["payu_payload"]["udf1"] == str(body["booking_id"])


def test_placeholder_hotels_cannot_be_booked(client, db_session, internal_headers):
    user, _ = _seed_user_and_service(db_session)
    resp = client.post("/booking", json={"user_id": user.id, "service_id": 999905, "booking_datetime": SLOT},
                       headers=internal_headers)
    assert resp.status_code == 404


def test_missing_booking_is_not_reported_as_confirmed(client, internal_headers):
    assert client.get("/booking/424242", headers=internal_headers).status_code == 404


def test_database_rejects_a_second_live_booking_for_a_slot(db_session):
    user, service = _seed_user_and_service(db_session)
    for _ in range(2):
        db_session.add(models.Booking(user_id=user.id, service_id=service.id, status="PENDING",
                                      booking_datetime=datetime(2026, 9, 1), amount=100.0))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_invoice_is_only_for_its_owner(client, db_session):
    def token(name):
        client.post("/auth/", json={"username": name, "email": f"{name}@example.com", "first_name": "A",
                                    "last_name": "B", "password": "test-password", "role": "guest"})
        data = {"username": name, "password": "test-password"}
        return {"Authorization": f"Bearer {client.post('/auth/token', data=data).json()['access_token']}"}

    owner, other = token("owner"), token("other")
    _, service = _seed_user_and_service(db_session)
    user = db_session.query(models.Users).filter_by(username="owner").one()
    booking = models.Booking(user_id=user.id, service_id=service.id, status="CONFIRMED",
                             booking_datetime=datetime(2026, 9, 1), amount=100.0)
    db_session.add(booking)
    db_session.commit()
    url = f"/user/bookings/{booking.id}/invoice"
    assert client.get(url, headers=owner).status_code == 200
    assert client.get(url, headers=other).status_code == 404
    assert client.get("/user/bookings", headers=owner).json()[0]["destination"] == "Test Hotel"


def test_download_invoice(client, db_session, internal_headers, tmp_path):
    user, service = _seed_user_and_service(db_session)
    pdf = tmp_path / "inv.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    booking = models.Booking(user_id=user.id, service_id=service.id, status="CONFIRMED",
                             booking_datetime=datetime(2026, 9, 1), amount=100.0, invoice_path=str(pdf))
    db_session.add(booking)
    db_session.commit()
    resp = client.get(f"/booking/{booking.id}/download", headers=internal_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"


def test_download_invoice_missing(client, internal_headers):
    assert client.get("/booking/9999/download", headers=internal_headers).status_code == 404


def test_failed_slot_can_be_rebooked(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    first = client.post("/booking", json=_payload(user, service), headers=internal_headers).json()
    db_session.get(models.Booking, first["booking_id"]).status = "FAILED"
    db_session.commit()
    assert client.post("/booking", json=_payload(user, service), headers=internal_headers).status_code == 200
