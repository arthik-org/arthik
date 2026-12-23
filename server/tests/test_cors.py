"""CORS middleware is configured on the FastAPI app."""

from fastapi.testclient import TestClient

from main import app


def test_cors_preflight_allows_origin():
    client = TestClient(app)
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code in (200, 204)
    assert response.headers.get("access-control-allow-origin") == "*"


def test_cors_response_includes_allow_origin():
    client = TestClient(app)
    response = client.get("/health", headers={"Origin": "https://example.com"})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "*"
