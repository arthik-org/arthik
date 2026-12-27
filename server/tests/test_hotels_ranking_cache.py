"""Hotel search against real rows, ranking maths and the Redis cache wrapper."""

from datetime import datetime
from types import SimpleNamespace

import models
from utils import cache
from utils.ranking import calculate_ranking_score


def _hotel(db, provider, name, price, rating, location="Goa", tags=None, type_="HOTEL"):
    svc = models.Service(provider_id=provider.id, name=name, type=type_, price=price, rating=rating,
                         location=location, tags=tags or [], is_available=True)
    db.add(svc)
    return svc


def _seed(db):
    prov = models.LocalProvider(name="P", city="Goa")
    db.add(prov)
    db.flush()
    _hotel(db, prov, "Cheap Pool", 1000, 4.0, tags=["pool"])
    _hotel(db, prov, "Pricey Plain", 9000, 4.9, tags=["spa"])
    _hotel(db, prov, "Beach Tour", 500, 5.0, type_="TOUR")
    _hotel(db, prov, "Delhi Inn", 2000, 3.0, location="Delhi")
    db.commit()


def test_search_filters_and_ranks(client, db_session):
    _seed(db_session)
    body = client.get("/hotels/search", params={"location": "goa", "facilities": "pool"}).json()
    names = [r["service"]["name"] for r in body]
    assert names == ["Cheap Pool", "Pricey Plain"]  # tours and other cities excluded, pool match ranks first
    assert body[0]["score"] > body[1]["score"]


def test_search_budget_and_rating_filters(client, db_session):
    _seed(db_session)
    body = client.get("/hotels/search", params={"location": "goa", "budget_max": 2000}).json()
    assert [r["service"]["name"] for r in body] == ["Cheap Pool"]
    body = client.get("/hotels/search", params={"location": "goa", "rating_min": 4.5}).json()
    assert [r["service"]["name"] for r in body] == ["Pricey Plain"]


def test_search_returns_nothing_rather_than_placeholders(client):
    assert client.get("/hotels/search", params={"location": "goa"}).json() == []


def test_search_checks_dates_and_availability(client, db_session):
    _seed(db_session)
    hotel = db_session.query(models.Service).filter_by(name="Cheap Pool").one()
    db_session.add(models.Booking(service_id=hotel.id, status="PENDING", amount=1000,
                                  booking_datetime=datetime(2099, 3, 2, 14)))
    db_session.commit()
    params = {"location": "goa", "checkin": "2099-03-01", "checkout": "2099-03-04"}
    names = [r["service"]["name"] for r in client.get("/hotels/search", params=params).json()]
    assert names == ["Pricey Plain"]
    params["checkout"] = "2099-03-01"
    assert client.get("/hotels/search", params=params).status_code == 400


def test_ranking_stays_in_range_for_bad_ratings():
    svc = SimpleNamespace(price=100, rating=50, tags=["Pool"], location="Goa", provider=None)
    assert calculate_ranking_score(svc, {"location": "goa", "facilities": ["pool", "pool"]}, 100, 100) == 1.0


def test_search_rejects_non_numeric_budget(client):
    assert client.get("/hotels/search", params={"budget_max": "lots"}).status_code == 422


def test_ranking_prefers_cheaper_higher_rated_matching_service():
    prov = SimpleNamespace(city="Goa")
    good = SimpleNamespace(price=100, rating=5, tags=["pool"], location="Goa", provider=prov)
    bad = SimpleNamespace(price=900, rating=2, tags=[], location="Elsewhere", provider=SimpleNamespace(city="X"))
    crit = {"location": "Goa", "facilities": ["pool"]}
    assert calculate_ranking_score(good, crit, 100, 900) > calculate_ranking_score(bad, crit, 100, 900)


def test_ranking_handles_equal_prices_and_missing_rating():
    svc = SimpleNamespace(price=100, rating=None, tags=None, location=None, provider=None)
    assert 0 <= calculate_ranking_score(svc, {"location": "x", "facilities": []}, 100, 100) <= 1


class FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value


class BrokenRedis:
    def get(self, key):
        raise ConnectionError("down")

    def setex(self, *a):
        raise ConnectionError("down")


def test_cache_roundtrip(monkeypatch):
    monkeypatch.setattr(cache, "redis_client", FakeRedis())
    cache.set_cache("k", [{"a": 1}], ttl_minutes=1)
    assert cache.get_cache("k") == [{"a": 1}]
    assert cache.get_cache("missing") is None


def test_cache_degrades_gracefully(monkeypatch):
    monkeypatch.setattr(cache, "redis_client", None)
    cache.set_cache("k", 1)
    assert cache.get_cache("k") is None
    monkeypatch.setattr(cache, "redis_client", BrokenRedis())
    cache.set_cache("k", 1)
    assert cache.get_cache("k") is None


def test_search_uses_cache(client, db_session, monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(cache, "redis_client", fake)
    _seed(db_session)
    first = client.get("/hotels/search", params={"location": "goa"}).json()
    assert fake.store
    db_session.query(models.Service).delete()
    db_session.commit()
    assert client.get("/hotels/search", params={"location": "goa"}).json() == first
