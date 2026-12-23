"""Booking validation edge cases, invoice download and mock-hotel fallback."""

from datetime import datetime

import models
from tests.test_booking_txn import _seed_user_and_service

SLOT = "2026-09-01T10:00:00"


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


def test_mock_hotel_booking_returns_payload_without_persisting(client, db_session, internal_headers):
    user, _ = _seed_user_and_service(db_session)
    resp = client.post("/booking", json={"user_id": user.id, "service_id": 999905, "booking_datetime": SLOT},
                       headers=internal_headers)
    assert resp.status_code == 200
    assert resp.json()["payu_payload"]["amount"] == "8500.00"
    assert db_session.query(models.Booking).count() == 0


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
