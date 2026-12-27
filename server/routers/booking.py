import hashlib
import os
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from internal_auth import verify_internal_key
from models import INACTIVE_STATUSES, Booking, Service, Users, booking_hold_cutoff
from payu import payu_credentials

router = APIRouter(prefix="/booking", tags=["booking"])

SLOT_TAKEN = "Service already booked for this time slot"

class BookingCreate(BaseModel):
    user_id: str
    service_id: int
    booking_datetime: datetime
    special_requests: str = ""

@router.post("")
def create_booking(
    booking_in: BookingCreate, 
    db: Session = Depends(get_db), 
    _auth: bool = Depends(verify_internal_key)
):
    user_id = booking_in.user_id
    
    if booking_in.booking_datetime.replace(tzinfo=None) < datetime.now() - timedelta(days=1):
        raise HTTPException(status_code=400, detail="Booking date is in the past")

    # Release this slot if whoever held it never paid.
    db.query(Booking).filter(
        Booking.service_id == booking_in.service_id,
        Booking.booking_datetime == booking_in.booking_datetime,
        Booking.status == "PENDING",
        Booking.created_at < booking_hold_cutoff(),
    ).update({"status": "FAILED"})

    existing = db.query(Booking).filter(
        Booking.service_id == booking_in.service_id,
        Booking.booking_datetime == booking_in.booking_datetime,
        Booking.status.notin_(INACTIVE_STATUSES)
    ).with_for_update().first()

    if existing:
        raise HTTPException(status_code=400, detail=SLOT_TAKEN)

    service = db.query(Service).filter(Service.id == booking_in.service_id).first()
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    if not service.is_available:
        raise HTTPException(status_code=400, detail="Service is not available")

    merchant_key, salt = payu_credentials()

    user = db.query(Users).filter(Users.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    booking = Booking(
        user_id=user_id,
        service_id=booking_in.service_id,
        booking_datetime=booking_in.booking_datetime,
        special_requests=booking_in.special_requests,
        amount=service.price,
        status='PENDING'
    )
    db.add(booking)
    try:
        db.flush()  # assigns booking.id; the unique index rejects a concurrent duplicate
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail=SLOT_TAKEN) from None
    
    # Prepare PayU hash
    txnid = f"TXN_{booking.id}_{int(datetime.now().timestamp())}"
    amount = f"{service.price:.2f}"
    productinfo = service.name
    firstname = user.first_name or "Guest"
    email = user.email
    
    hash_string = f"{merchant_key}|{txnid}|{amount}|{productinfo}|{firstname}|{email}|{booking.id}||||||||||{salt}"
    payment_hash = hashlib.sha512(hash_string.encode()).hexdigest()
    
    booking.payment_id = txnid
    db.commit()
    
    return {
        "booking_id": booking.id,
        "payu_payload": {
            "key": merchant_key,
            "txnid": txnid,
            "amount": amount,
            "productinfo": productinfo,
            "firstname": firstname,
            "email": email,
            "phone": "9999999999", # placeholder
            "udf1": str(booking.id),
            "surl": os.getenv("PAYU_SUCCESS_URL"),
            "furl": os.getenv("PAYU_FAILURE_URL"),
            "hash": payment_hash,
            "service_provider": "payu_paisa"
        }
    }

@router.get("/{id}")
def get_booking(
    id: int, 
    db: Session = Depends(get_db), 
    _auth: bool = Depends(verify_internal_key)
):
    booking = db.query(Booking).filter(Booking.id == id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
        
    return {
        "id": booking.id,
        "user_id": booking.user_id,
        "status": booking.status,
        "amount": booking.amount,
        "datetime": booking.booking_datetime,
        "service_name": booking.service.name if booking.service else None,
        "invoice_path": booking.invoice_path
    }

@router.get("/{id}/download")
def download_invoice(
    id: int, 
    db: Session = Depends(get_db), 
    _auth: bool = Depends(verify_internal_key)
):
    booking = db.query(Booking).filter(Booking.id == id).first()
    if not booking or not booking.invoice_path:
        raise HTTPException(status_code=404, detail="Invoice not found")
        
    if not os.path.exists(booking.invoice_path):
        raise HTTPException(status_code=404, detail="Invoice file not found on server")
        
    return FileResponse(
        booking.invoice_path, 
        media_type='application/pdf', 
        filename=f"invoice_{id}.pdf"
    )
