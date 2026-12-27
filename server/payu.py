import os

from fastapi import HTTPException


def payu_credentials() -> tuple[str, str]:
    """Merchant key and salt, or 503: nothing is signed without both."""
    key = os.getenv("PAYU_MERCHANT_KEY", "")
    salt = os.getenv("PAYU_MERCHANT_SALT", "")
    if not key or not salt:
        raise HTTPException(status_code=503, detail="Payments are not configured")
    return key, salt
