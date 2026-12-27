import os
import ssl
from urllib.parse import parse_qsl, urlencode

import certifi
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

def _ssl_disabled(url: str) -> bool:
    return "sslmode=disable" in url


def _verification_disabled() -> bool:
    return os.getenv("DATABASE_SSL_VERIFY", "true").lower() == "false"


def build_ssl_context(url: str) -> ssl.SSLContext | None:
    """Verify the server certificate unless the deployment explicitly opts out."""
    if _ssl_disabled(url):
        return None
    context = ssl.create_default_context(cafile=os.getenv("DATABASE_SSL_CA") or None)
    if _verification_disabled():
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def libpq_url(url: str) -> str:
    """The same TLS rules for libpq clients (the chat checkpointer)."""
    base, _, query = url.replace("postgresql+pg8000://", "postgresql://", 1).partition("?")
    params = dict(parse_qsl(query))
    if params.get("sslmode") != "disable":
        if _verification_disabled():
            params["sslmode"] = "require"
        else:
            params["sslmode"] = "verify-full"
            params["sslrootcert"] = os.getenv("DATABASE_SSL_CA") or certifi.where()
    return f"{base}?{urlencode(params)}"


DATABASE_URL = os.getenv("DATABASE_URL")

# SQLite fix for multi-threading
connect_args = {}

if not DATABASE_URL:
    DATABASE_URL = "sqlite:///:memory:"
    connect_args = {"check_same_thread": False}

# Vercel/Serverless Fix: Use pg8000 (pure python) for stability
if DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://"):
    # Ensure it uses the postgresql+pg8000 dialect
    if "postgresql+pg8000" not in DATABASE_URL:
        if DATABASE_URL.startswith("postgresql://"):
            DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+pg8000://", 1)
        else:
            DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+pg8000://", 1)
    
    # Strip query parameters that pg8000 connect() doesn't understand (like sslmode)
    if "?" in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.split("?")[0]
    
    ssl_context = build_ssl_context(os.getenv("DATABASE_URL", ""))
    if ssl_context:
        connect_args["ssl_context"] = ssl_context

try:
    engine = create_engine(DATABASE_URL, connect_args=connect_args)
except Exception as e:
    print(f"Warning: Failed to create engine for {DATABASE_URL}: {e}")
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
