"""Payment initiation, verification, and sandbox simulator routes."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.core.database import get_db
from app.core.security import get_optional_user
from app.schemas.payments import PaymentInitiateRequest, PaymentVerifyRequest
from app.services import payment_service

router = APIRouter(prefix="/api/payments", tags=["Payments"])


@router.post("/initiate")
def initiate_payment(
    req: PaymentInitiateRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    return payment_service.initiate_payment(db, req, user)


@router.post("/verify")
def verify_payment(req: PaymentVerifyRequest, db: Database = Depends(get_db)):
    return payment_service.verify_payment(db, req)


@router.get("/sandbox/{authority}")
def get_sandbox_payment(authority: str, db: Database = Depends(get_db)):
    pay = db.payments.find_one({"authority": authority})
    if not pay:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="تراکنش یافت نشد.")
    pay.pop("_id", None)
    return {"payment": pay}
