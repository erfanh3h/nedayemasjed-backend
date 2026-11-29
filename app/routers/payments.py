"""Payment initiation, card-to-card receipt submission, verification, and sandbox routes."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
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


@router.post("/card-transfer")
async def card_transfer_payment(
    purpose: str = Form(...),
    target_id: str = Form(...),
    amount_toman: int = Form(...),
    receipt_file: UploadFile = File(...),
    guest_name: Optional[str] = Form(default=None),
    guest_mobile: Optional[str] = Form(default=None),
    tracking_ref: str = Form(default=""),
    description: str = Form(default=""),
    is_anonymous_public: bool = Form(default=False),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    return await payment_service.submit_card_transfer_payment(
        db=db,
        purpose=purpose,
        target_id=target_id,
        amount_toman=amount_toman,
        receipt_file=receipt_file,
        user=user,
        guest_name=guest_name,
        guest_mobile=guest_mobile,
        tracking_ref=tracking_ref,
        description=description,
        is_anonymous_public=is_anonymous_public,
    )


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
