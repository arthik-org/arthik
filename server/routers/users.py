from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette import status

from database import get_db
from models import Users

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
    
    return db.query(Booking).filter(Booking.user_id == user.get('id')).order_by(Booking.created_at.desc()).all()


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