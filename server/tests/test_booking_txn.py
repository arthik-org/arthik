"""Booking create + double-booking guard."""

from datetime import datetime

import models


def _seed_user_and_service(db):
    user = models.Users(
        email="booker@example.com",
        username="booker",
        first_name="Test",
        hashed_password="pw",
        role="guest",
    )
    db.add(user)
    db.flush()

    provider = models.LocalProvider(name="Test Prov", city="Hyderabad")
    db.add(provider)
    db.flush()

    service = models.Service(
        provider_id=provider.id,
        name="Test Hotel",
        type="HOTEL",
        price=100.0,
        is_available=True,
        location="Hyderabad",
        rating=4.5,
    )
    db.add(service)
    db.commit()
    return user, service


def test_create_booking_starts_pending(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    payload = {
        "user_id": user.id,
        "service_id": service.id,
        "booking_datetime": "2026-05-12T10:00:00",
        "special_requests": "Late checkout",
    }
    resp = client.post("/booking", json=payload, headers=internal_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "booking_id" in body
    assert "payu_payload" in body
    assert body["payu_payload"]["hash"]

    booking = db_session.query(models.Booking).filter(models.Booking.id == body["booking_id"]).one()
    assert booking.status == "PENDING"
    assert booking.payment_id.startswith("TXN_")


def test_double_booking_rejected(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    payload = {
        "user_id": user.id,
        "service_id": service.id,
        "booking_datetime": "2026-05-12T10:00:00",
        "special_requests": "None",
    }
    resp1 = client.post("/booking", json=payload, headers=internal_headers)
    assert resp1.status_code == 200

    resp2 = client.post("/booking", json=payload, headers=internal_headers)
    assert resp2.status_code == 400
    assert "already booked" in resp2.json()["detail"]


def test_booking_status_confirmed_via_get(client, db_session, internal_headers):
    user, service = _seed_user_and_service(db_session)
    booking = models.Booking(
        user_id=user.id,
        service_id=service.id,
        status="CONFIRMED",
        booking_datetime=datetime(2026, 6, 1, 12, 0, 0),
        amount=100.0,
    )
    db_session.add(booking)
    db_session.commit()

    resp = client.get(f"/booking/{booking.id}", headers=internal_headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "CONFIRMED"
