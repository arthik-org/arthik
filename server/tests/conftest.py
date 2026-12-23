"""Shared pytest fixtures. Env defaults must be set before app imports."""

import os

# Dummy credentials so importing bot.py / ChatOpenAI does not fail in CI.
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-bytes-long")
os.environ.setdefault("INTERNAL_API_KEY", "test-internal-key")
os.environ.setdefault("PAYU_MERCHANT_KEY", "test-merchant-key")
os.environ.setdefault("PAYU_MERCHANT_SALT", "test-merchant-salt")
os.environ.setdefault("PAYU_SUCCESS_URL", "http://localhost:8000/payment/callback/success")
os.environ.setdefault("PAYU_FAILURE_URL", "http://localhost:8000/payment/callback/failure")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")
os.environ.setdefault("BASETEN_API_KEY", "test-baseten-key")
os.environ.setdefault("SERPER_API_KEY", "test-serper-key")
os.environ.setdefault("OPENAI_API_KEY", "test-openai-key")
os.environ.setdefault("PDF_TEMP_PATH", "/tmp/pdfs")
# Force in-memory SQLite for tests unless a real DATABASE_URL is provided for local runs.
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models  # noqa: F401 — register metadata
from database import Base, get_db
from main import app


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    Session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def internal_headers():
    return {"X-Internal-Key": os.environ["INTERNAL_API_KEY"]}
