import hmac
import os

from dotenv import load_dotenv
from fastapi import Header, HTTPException, status

load_dotenv()


async def verify_internal_key(x_internal_key: str = Header(..., alias="X-Internal-Key")):
    """Guard service-to-service endpoints. Fails closed when INTERNAL_API_KEY is not configured."""
    expected = os.getenv("INTERNAL_API_KEY")
    if not expected or not hmac.compare_digest(x_internal_key.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Invalid Internal API Key",
        )
