from fastapi import Header, HTTPException, status
import hmac
import os
from dotenv import load_dotenv

load_dotenv()
INTERNAL_SECRET = os.getenv("INTERNAL_API_KEY")
if not INTERNAL_SECRET:
    raise RuntimeError("INTERNAL_API_KEY environment variable is required")

async def verify_internal_key(x_internal_key: str = Header(..., alias="X-Internal-Key")):
    if not hmac.compare_digest(x_internal_key.encode(), INTERNAL_SECRET.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Invalid Internal API Key"
        )
