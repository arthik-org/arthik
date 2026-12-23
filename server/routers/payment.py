import hashlib
import hmac
import logging
import os
import urllib.parse

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from internal_auth import verify_internal_key
from models import Booking
from pdfs.invoice import generate_invoice_pdf

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payment", tags=["payment"])


class InitiatePayment(BaseModel):
    amount: float = Field(gt=0)
    email: str
    name: str
    phone: str
    orderId: str


@router.post("/initiate")
async def initiate_payment(payment_in: InitiatePayment, _auth: None = Depends(verify_internal_key)):
    """
    Direct initiation endpoint mirroring the TypeScript structure.
    Useful for manual triggers or frontend-driven payment flows.
    """
    merchant_key = os.getenv("PAYU_MERCHANT_KEY", "")
    salt = os.getenv("PAYU_MERCHANT_SALT", "")
    txnid = f"TXN_{payment_in.orderId}_{int(os.getpid())}"
    amount_str = f"{payment_in.amount:.2f}"

    # Hash sequence: key|txnid|amount|productinfo|firstname|email|udf1|udf2|udf3|udf4|udf5||||||salt
    hash_string = (
        f"{merchant_key}|{txnid}|{amount_str}|{payment_in.orderId}|{payment_in.name}|"
        f"{payment_in.email}|{payment_in.orderId}||||||||||{salt}"
    )
    payment_hash = hashlib.sha512(hash_string.encode()).hexdigest()

    return {
        "key": merchant_key,
        "txnid": txnid,
        "amount": amount_str,
        "productinfo": payment_in.orderId,
        "firstname": payment_in.name,
        "email": payment_in.email,
        "phone": payment_in.phone,
        "udf1": payment_in.orderId,
        "surl": os.getenv("PAYU_SUCCESS_URL"),
        "furl": os.getenv("PAYU_FAILURE_URL"),
        "hash": payment_hash,
        "service_provider": "payu_paisa",
    }


def verify_payu_hash(form_data: dict, salt: str) -> bool:
    """Verify PayU's reverse hash: salt|status|||||||||||udf1|email|firstname|productinfo|amount|txnid|key."""
    status = form_data.get("status", "")
    txnid = form_data.get("txnid", "")
    amount = form_data.get("amount", "")
    productinfo = form_data.get("productinfo", "")
    firstname = form_data.get("firstname", "")
    email = form_data.get("email", "")
    posted_hash = form_data.get("hash", "")
    key = form_data.get("key", "")
    udf1 = form_data.get("udf1", "")

    hash_vars_seq = [salt, status, "", "", "", "", "", "", "", "", "", udf1, email, firstname, productinfo, amount, txnid, key]
    hash_string = "|".join(str(v) for v in hash_vars_seq)

    calculated_hash = hashlib.sha512(hash_string.encode()).hexdigest()
    return hmac.compare_digest(calculated_hash, str(posted_hash).lower())


def _frontend_url(path: str, **params) -> str:
    base = os.getenv("FRONTEND_URL", "http://localhost:5173")
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    return f"{base}/payment/{path}" + (f"?{query}" if query else "")


def _amount_matches(posted: str, expected: float | None) -> bool:
    try:
        return expected is not None and f"{float(posted):.2f}" == f"{expected:.2f}"
    except (TypeError, ValueError):
        return False


@router.post("/callback/success")
async def payu_success_callback(request: Request, db: Session = Depends(get_db)):
    form_dict = dict(await request.form())
    txnid = form_dict.get("txnid", "unknown")
    status = form_dict.get("status")
    logger.info("PayU success callback received for %s", txnid)

    is_valid = verify_payu_hash(form_dict, os.getenv("PAYU_MERCHANT_SALT", ""))
    key_ok = hmac.compare_digest(str(form_dict.get("key", "")), os.getenv("PAYU_MERCHANT_KEY", ""))

    if not (is_valid and key_ok and status == "success"):
        logger.warning("PayU verification failed for %s (hash=%s, key=%s, status=%s)", txnid, is_valid, key_ok, status)
        return RedirectResponse(_frontend_url("failure", txnid=txnid, error="hash_mismatch"), status_code=303)

    booking_id = form_dict.get("udf1")
    if not booking_id:
        return RedirectResponse(_frontend_url("failure", txnid=txnid, error="missing_order_id"), status_code=303)

    try:
        booking = db.query(Booking).filter(Booking.id == int(booking_id)).first()
    except ValueError:
        return RedirectResponse(_frontend_url("failure", txnid=txnid, error="invalid_order_id"), status_code=303)

    try:
        if booking is None:
            # Mock-hotel bookings are never persisted; the signed callback is all there is.
            logger.info("Booking %s not found in DB (mock booking?)", booking_id)
        elif booking.status == "CONFIRMED":
            logger.info("Booking %s already confirmed; ignoring replay", booking_id)
        else:
            if booking.payment_id and booking.payment_id != txnid:
                logger.warning("txnid mismatch for booking %s", booking_id)
                return RedirectResponse(_frontend_url("failure", txnid=txnid, error="txn_mismatch"), status_code=303)
            if not _amount_matches(form_dict.get("amount"), booking.amount):
                logger.warning("Amount mismatch for booking %s", booking_id)
                return RedirectResponse(_frontend_url("failure", txnid=txnid, error="amount_mismatch"), status_code=303)
            booking.status = "CONFIRMED"
            try:
                pdf_path = os.path.join(os.getenv("PDF_TEMP_PATH", "/tmp"), f"invoice_{booking.id}.pdf")
                generate_invoice_pdf(booking, pdf_path)
                booking.invoice_path = pdf_path
            except Exception:
                logger.exception("Failed to generate invoice for booking %s", booking_id)
            db.commit()
            logger.info("Booking %s marked as CONFIRMED", booking_id)
    except Exception:
        db.rollback()
        logger.exception("Error handling PayU success callback for %s", txnid)
        return RedirectResponse(_frontend_url("failure", error="internal_callback_error"), status_code=303)

    return RedirectResponse(_frontend_url("success", txnid=txnid), status_code=303)


@router.post("/callback/failure")
async def payu_failure_callback(request: Request, db: Session = Depends(get_db)):
    form_dict = dict(await request.form())
    txnid = form_dict.get("txnid", "unknown")
    logger.info("PayU failure callback received for %s", txnid)

    # Only a correctly signed callback may change booking state, and only while it is still pending.
    signed = verify_payu_hash(form_dict, os.getenv("PAYU_MERCHANT_SALT", ""))
    booking_id = form_dict.get("udf1")
    if signed and booking_id:
        try:
            booking = db.query(Booking).filter(Booking.id == int(booking_id)).first()
            if booking and booking.status == "PENDING":
                booking.status = "FAILED"
                db.commit()
        except ValueError:
            pass
        except Exception:
            db.rollback()
            logger.exception("Failed to mark booking %s as failed", booking_id)

    error_msg = form_dict.get("error_Message") or form_dict.get("field9") or "Payment Failed"
    return RedirectResponse(_frontend_url("failure", txnid=txnid, error=error_msg), status_code=303)
