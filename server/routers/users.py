import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette import status

from database import get_db
from models import Users
from pdfs.invoice import generate_invoice_pdf

from .auth import get_current_user

router = APIRouter(
    prefix="/user",
    tags=["user"]
)



db_dependency = Annotated[Session, Depends(get_db)]
user_dependency = Annotated[dict, Depends(get_current_user)]
bcrypt_context = CryptContext(schemes=["bcrypt"], deprecated="auto")




class UserVerification(BaseModel):
    password: str
    new_password: str = Field(min_length=6)


@router.get("/", status_code=status.HTTP_200_OK)
async def get_user(user: user_dependency, db: db_dependency):
    if user is None:
        raise HTTPException(status_code=401, detail='Authentication Failed')
    record = db.query(Users).filter(Users.id == user.get('id')).first()
    if record is None:
        raise HTTPException(status_code=404, detail='User not found')
    return {
        "id": record.id,
        "email": record.email,
        "username": record.username,
        "first_name": record.first_name,
        "last_name": record.last_name,
        "role": record.role,
        "is_active": record.is_active,
        "preferred_language": record.preferred_language,
        "room_number": record.room_number,
    }


@router.get("/bookings", status_code=status.HTTP_200_OK)
async def get_user_bookings(user: user_dependency, db: db_dependency):
    from models import Booking
    if user is None:
        raise HTTPException(status_code=401, detail='Authentication Failed')
    
    bookings = db.query(Booking).filter(Booking.user_id == user.get('id')).order_by(Booking.created_at.desc()).all()
    return [
        {
            "id": b.id,
            "destination": b.service.name if b.service else "Unknown",
            "date": b.booking_datetime,
            "status": b.status,
            "amount": f"INR {b.amount:,.2f}" if b.amount is not None else "",
            "transaction_id": b.payment_id,
        }
        for b in bookings
    ]


@router.get("/bookings/{booking_id}/invoice")
def get_invoice(booking_id: int, user: user_dependency, db: db_dependency):
    from models import Booking
    booking = db.query(Booking).filter(Booking.id == booking_id, Booking.user_id == user.get('id')).first()
    if booking is None or booking.status != "CONFIRMED":
        raise HTTPException(status_code=404, detail='Invoice not found')
    # Regenerated on demand: the temporary copy does not survive restarts.
    path = os.path.join(os.getenv("PDF_TEMP_PATH", "/tmp"), f"invoice_{booking.id}.pdf")
    generate_invoice_pdf(booking, path)
    return FileResponse(path, media_type="application/pdf", filename=f"invoice_{booking.id}.pdf")


@router.put("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(user: user_dependency, db: db_dependency, user_verification: UserVerification):
    if user is None:
        raise HTTPException(status_code=401, detail='Authentication Failed')
    
    user_model = db.query(Users).filter(Users.id == user.get('id')).first()

    if (
        user_model is None
        or not user_model.hashed_password
        or not bcrypt_context.verify(user_verification.password, user_model.hashed_password)
    ):
        raise HTTPException(status_code=401, detail='Error on password change')
    user_model.hashed_password = bcrypt_context.hash(user_verification.new_password)
    db.add(user_model)
    db.commit()