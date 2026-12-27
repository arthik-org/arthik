import hashlib
import hmac
import logging
import os
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db
from internal_auth import verify_internal_key
from models import INACTIVE_STATUSES, Booking, booking_hold_cutoff
from payu import payu_credentials
from pdfs.invoice import generate_invoice_pdf

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payment", tags=["payment"])


class InitiatePayment(BaseModel):
    booking_id: int


@router.post("/initiate")
def initiate_payment(
    payment_in: InitiatePayment,
    db: Session = Depends(get_db),
    _auth: None = Depends(verify_internal_key),
):
    """Sign a payment for a stored pending booking. Amount and payer come from the database."""
    merchant_key, salt = payu_credentials()
    booking = db.query(Booking).filter(Booking.id == payment_in.booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.status != "PENDING" or not booking.payment_id:
        raise HTTPException(status_code=409, detail="Booking is not awaiting payment")
    if booking.created_at and booking.created_at < booking_hold_cutoff():
        raise HTTPException(status_code=409, detail="This booking expired; please book again")

    txnid = booking.payment_id
    amount_str = f"{booking.amount:.2f}"
    productinfo = booking.service.name
    firstname = booking.user.first_name or "Guest"
    email = booking.user.email

    # Hash sequence: key|txnid|amount|productinfo|firstname|email|udf1|udf2|udf3|udf4|udf5||||||salt
    hash_string = (
        f"{merchant_key}|{txnid}|{amount_str}|{productinfo}|{firstname}|"
        f"{email}|{booking.id}||||||||||{salt}"
    )

    return {
        "key": merchant_key,
        "txnid": txnid,
        "amount": amount_str,
        "productinfo": productinfo,
        "firstname": firstname,
        "email": email,
        "phone": "9999999999",  # placeholder; accounts store no phone number
        "udf1": str(booking.id),
        "surl": os.getenv("PAYU_SUCCESS_URL"),
        "furl": os.getenv("PAYU_FAILURE_URL"),
        "hash": hashlib.sha512(hash_string.encode()).hexdigest(),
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

    merchant_key, salt = payu_credentials()
    is_valid = verify_payu_hash(form_dict, salt)
    key_ok = hmac.compare_digest(str(form_dict.get("key", "")), merchant_key)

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
            logger.warning("Signed callback for unknown booking %s", booking_id)
            return RedirectResponse(_frontend_url("failure", txnid=txnid, error="unknown_booking"), status_code=303)
        elif booking.status == "CONFIRMED":
            logger.info("Booking %s already confirmed; ignoring replay", booking_id)
        elif booking.status == "CANCELLED":
            logger.warning("Payment received for cancelled booking %s", booking_id)
            return RedirectResponse(_frontend_url("failure", txnid=txnid, error="booking_cancelled"), status_code=303)
        else:
            if booking.payment_id and booking.payment_id != txnid:
                logger.warning("txnid mismatch for booking %s", booking_id)
                return RedirectResponse(_frontend_url("failure", txnid=txnid, error="txn_mismatch"), status_code=303)
            if not _amount_matches(form_dict.get("amount"), booking.amount):
                logger.warning("Amount mismatch for booking %s", booking_id)
                return RedirectResponse(_frontend_url("failure", txnid=txnid, error="amount_mismatch"), status_code=303)
            if booking.status == "FAILED" and db.query(Booking).filter(
                Booking.id != booking.id,
                Booking.service_id == booking.service_id,
                Booking.booking_datetime == booking.booking_datetime,
                Booking.status.notin_(INACTIVE_STATUSES),
            ).first():
                logger.error("REFUND NEEDED: %s paid for expired booking %s; slot taken", txnid, booking_id)
                return RedirectResponse(_frontend_url("failure", txnid=txnid, error="booking_expired"), status_code=303)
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
    signed = verify_payu_hash(form_dict, payu_credentials()[1])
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
