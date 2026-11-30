"""Payment initiation, card-to-card receipt submission, verification, and sandbox routes."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pymongo.database import Database

from app.core.database import get_db
from app.core.security import get_optional_user
from app.schemas.payments import PaymentInitiateRequest, PaymentVerifyRequest
from app.services import payment_service

router = APIRouter(prefix="/api/payments", tags=["Payments"])

_PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _parse_amount_toman(raw: str) -> int:
    cleaned = str(raw or "").translate(_PERSIAN_DIGITS).replace(",", "").replace("٬", "").strip()
    if not cleaned or not cleaned.isdigit():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="مبلغ واریزی باید یک عدد صحیح معتبر (به تومان) باشد.",
        )
    return int(cleaned)


def _parse_bool_flag(raw: Optional[str]) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in ("1", "true", "yes", "on")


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
    amount_toman: str = Form(...),
    receipt_file: Optional[UploadFile] = File(default=None),
    receipt: Optional[UploadFile] = File(default=None),
    guest_name: Optional[str] = Form(default=None),
    guest_mobile: Optional[str] = Form(default=None),
    tracking_ref: str = Form(default=""),
    tracking_reference: str = Form(default=""),
    description: str = Form(default=""),
    is_anonymous_public: Optional[str] = Form(default="false"),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    uploaded_file = receipt_file or receipt
    if uploaded_file is None or not (uploaded_file.filename or "").strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="لطفاً تصویر فیش واریزی کارت به کارت را انتخاب و ارسال کنید.",
        )
    parsed_amount = _parse_amount_toman(amount_toman)
    resolved_ref = (tracking_ref or tracking_reference or "").strip()
    return await payment_service.submit_card_transfer_payment(
        db=db,
        purpose=purpose.strip(),
        target_id=target_id.strip(),
        amount_toman=parsed_amount,
        receipt_file=uploaded_file,
        user=user,
        guest_name=guest_name,
        guest_mobile=guest_mobile,
        tracking_ref=resolved_ref,
        description=description,
        is_anonymous_public=_parse_bool_flag(is_anonymous_public),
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
