def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_hotels_search(client, internal_headers):
    # Empty DB falls back to mock hotels in the hotels router.
    response = client.get("/hotels/search?location=Hyderabad", headers=internal_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)
