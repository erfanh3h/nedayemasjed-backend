"""Donation campaign, direct gateway, and card-to-card receipt payment service."""

import uuid
from typing import Any, Dict, Optional, Tuple
import httpx
from fastapi import HTTPException, UploadFile, status
from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import utc_now
from app.schemas.common import new_id
from app.schemas.payments import (
    CardPaymentReviewRequest,
    CashPaymentCreateRequest,
    PaymentInitiateRequest,
    PaymentVerifyRequest,
)
from app.services import resolve_actor
from app.services.media_service import save_public_upload_bytes
from app.services.receipt_analyzer import analyze_receipt_image
from app.services.settings_service import get_site_settings


def _clean_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    return out


def _resolve_payment_target(
    db: Database,
    purpose: str,
    target_id: str,
    requested_amount: int,
    allow_guest_global: bool,
) -> Tuple[str, str, int, bool]:
    """Resolve target_id, target_title, final amount_toman, and guest allowance."""
    if purpose == "donation":
        campaign = db.campaigns.find_one({"$or": [{"id": target_id}, {"slug": target_id}]})
        if not campaign or not campaign.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="پویش یا صندوق نذورات مورد نظر فعال نیست.",
            )
        return (
            campaign["id"],
            campaign["title"],
            int(requested_amount),
            bool(allow_guest_global and campaign.get("allow_guest", True)),
        )

    reg = db.event_registrations.find_one({"id": target_id})
    if not reg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ثبت‌نام رویداد یافت نشد.")
    if reg.get("status") == "confirmed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="هزینه این ثبت‌نام قبلاً پرداخت شده است.")
    return (
        reg["id"],
        f"هزینه رویداد: {reg['event_title']}",
        int(reg.get("amount_toman") or requested_amount),
        bool(allow_guest_global),
    )


def _credit_payment_target(db: Database, payment: Dict[str, Any]) -> None:
    """Credit campaign collected amount or confirm paid event registration."""
    if payment["purpose"] == "donation":
        db.campaigns.update_one(
            {"id": payment["target_id"]},
            {"$inc": {"collected_amount_toman": int(payment["amount_toman"])}},
        )
    elif payment["purpose"] == "event":
        reg = db.event_registrations.find_one({"id": payment["target_id"]})
        if reg and reg.get("status") != "confirmed":
            db.event_registrations.update_one({"id": reg["id"]}, {"$set": {"status": "confirmed"}})
            db.events.update_one({"id": reg["event_id"]}, {"$inc": {"registered_count": 1}})


def initiate_payment(
    db: Database,
    req: PaymentInitiateRequest,
    user: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    site_cfg = get_site_settings(db, public_only=False)
    features = site_cfg.get("features", {})
    gateway = features.get("active_payment_gateway", "sandbox")

    if gateway != "sandbox" and not features.get("enable_direct_gateway", False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=features.get("direct_gateway_note") or "درگاه پرداخت مستقیم هنوز فعال نشده است. لطفاً از روش کارت به کارت استفاده کنید.",
        )

    target_id, target_title, amount_toman, allow_guest = _resolve_payment_target(
        db=db,
        purpose=req.purpose,
        target_id=req.target_id,
        requested_amount=req.amount_toman,
        allow_guest_global=bool(features.get("allow_guest_donations", True)),
    )

    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=req.guest_name,
        guest_mobile=req.guest_mobile,
        require_auth=False,
        allow_guest=allow_guest,
    )

    authority = f"AUTH-{uuid.uuid4().hex[:14].upper()}"
    tracking_code = f"NDY-PAY-{uuid.uuid4().hex[:8].upper()}"
    settings = get_settings()
    callback_url = req.callback_url or f"{settings.PUBLIC_BASE_URL.rstrip('/')}/payment/callback"

    gateway_url = f"{callback_url}?authority={authority}&gateway={gateway}&mode=sandbox"
    if gateway == "zarinpal" and features.get("zarinpal_merchant_id"):
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    "https://api.zarinpal.com/pg/v4/payment/request.json",
                    json={
                        "merchant_id": features["zarinpal_merchant_id"],
                        "amount": amount_toman * 10,
                        "callback_url": callback_url,
                        "description": req.description or target_title,
                        "metadata": {"mobile": mobile},
                    },
                )
                data = resp.json().get("data", {})
                if data.get("authority"):
                    authority = data["authority"]
                    gateway_url = f"https://www.zarinpal.com/pg/StartPay/{authority}"
        except Exception:
            pass
    elif gateway == "zibal" and features.get("zibal_merchant_id"):
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    "https://gateway.zibal.ir/v1/request",
                    json={
                        "merchant": features["zibal_merchant_id"],
                        "amount": amount_toman * 10,
                        "callbackUrl": callback_url,
                        "description": req.description or target_title,
                        "mobile": mobile,
                    },
                )
                data = resp.json()
                if data.get("trackId"):
                    authority = str(data["trackId"])
                    gateway_url = f"https://gateway.zibal.ir/start/{authority}"
        except Exception:
            pass

    now = utc_now().isoformat()
    payment_doc = {
        "id": new_id("pay"),
        "tracking_code": tracking_code,
        "authority": authority,
        "ref_id": None,
        "gateway": gateway,
        "payment_method": "gateway",
        "purpose": req.purpose,
        "target_id": target_id,
        "target_title": target_title,
        "amount_toman": amount_toman,
        "description": req.description.strip() or target_title,
        "actor_type": actor_type,
        "user_id": user_id,
        "full_name": full_name,
        "mobile": mobile,
        "is_anonymous_public": req.is_anonymous_public,
        "status": "pending",
        "created_at": now,
        "verified_at": None,
    }
    db.payments.insert_one(payment_doc)

    if req.purpose == "event":
        db.event_registrations.update_one({"id": target_id}, {"$set": {"payment_id": payment_doc["id"]}})

    return {
        "payment": _clean_doc(payment_doc),
        "gateway": gateway,
        "authority": authority,
        "payment_url": gateway_url,
    }



def public_payment_summary(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Return payment status/receipt without exposing payer personal info publicly."""
    cleaned = _clean_doc(doc)
    return {
        "id": cleaned.get("id", ""),
        "tracking_code": cleaned.get("tracking_code", ""),
        "purpose": cleaned.get("purpose", ""),
        "target_id": cleaned.get("target_id", ""),
        "target_title": cleaned.get("target_title", ""),
        "amount_toman": cleaned.get("amount_toman", 0),
        "payment_method": cleaned.get("payment_method", ""),
        "status": cleaned.get("status", ""),
        "authority": cleaned.get("authority", ""),
        "ref_id": cleaned.get("ref_id", ""),
        "verified_at": cleaned.get("verified_at"),
        "created_at": cleaned.get("created_at"),
    }


def verify_payment(db: Database, req: PaymentVerifyRequest) -> Dict[str, Any]:
    payment = db.payments.find_one({"authority": req.authority})
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="تراکنش پرداخت یافت نشد.")

    if payment["status"] == "paid":
        return {"payment": public_payment_summary(payment), "already_verified": True}

    if req.status != "OK":
        db.payments.update_one(
            {"id": payment["id"]},
            {"$set": {"status": "failed", "verified_at": utc_now().isoformat()}},
        )
        updated = db.payments.find_one({"id": payment["id"]})
        assert updated is not None
        return {"payment": public_payment_summary(updated), "already_verified": False}

    ref_id = req.ref_id or f"REF-{uuid.uuid4().hex[:10].upper()}"
    now = utc_now().isoformat()
    db.payments.update_one(
        {"id": payment["id"]},
        {"$set": {"status": "paid", "ref_id": ref_id, "verified_at": now}},
    )
    _credit_payment_target(db, payment)

    updated = db.payments.find_one({"id": payment["id"]})
    assert updated is not None
    return {"payment": public_payment_summary(updated), "already_verified": False}


async def submit_card_transfer_payment(
    db: Database,
    purpose: str,
    target_id: str,
    amount_toman: int,
    receipt_file: UploadFile,
    user: Optional[Dict[str, Any]],
    guest_name: Optional[str] = None,
    guest_mobile: Optional[str] = None,
    tracking_ref: str = "",
    description: str = "",
    is_anonymous_public: bool = False,
) -> Dict[str, Any]:
    """Process card-to-card transfer with lightweight anti-fake receipt analysis."""
    site_cfg = get_site_settings(db, public_only=False)
    features = site_cfg.get("features", {})
    if not features.get("enable_card_transfer", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="روش واریز کارت به کارت در حال حاضر غیرفعال است.",
        )

    if amount_toman < 1000 or amount_toman > 500000000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="مبلغ واریزی باید بین ۱,۰۰۰ تا ۵۰۰,۰۰۰,۰۰۰ تومان باشد.",
        )

    resolved_target_id, target_title, final_amount, allow_guest = _resolve_payment_target(
        db=db,
        purpose=purpose,
        target_id=target_id,
        requested_amount=amount_toman,
        allow_guest_global=bool(features.get("allow_guest_donations", True)),
    )

    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=guest_name,
        guest_mobile=guest_mobile,
        require_auth=False,
        allow_guest=allow_guest,
    )

    raw_bytes = await receipt_file.read()
    analysis = analyze_receipt_image(db, raw_bytes)
    if not analysis["is_valid_image"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=analysis["warnings"][0] if analysis["warnings"] else "تصویر فیش معتبر نیست.",
        )
    if analysis["duplicate_type"] in ("exact", "near"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=analysis["warnings"][0],
        )

    saved = await save_public_upload_bytes(
        filename=receipt_file.filename or "receipt.jpg",
        raw_bytes=raw_bytes,
        folder="receipts",
        images_only=True,
        max_mb=10,
    )

    now = utc_now().isoformat()
    authority = f"CARD-{uuid.uuid4().hex[:12].upper()}"
    tracking_code = f"NDY-PAY-{uuid.uuid4().hex[:8].upper()}"
    auto_approved = bool(analysis["auto_approved"])
    pay_status = "paid" if auto_approved else "pending_review"
    ref_id = tracking_ref.strip() or (f"CARD-{uuid.uuid4().hex[:8].upper()}" if auto_approved else None)

    payment_doc = {
        "id": new_id("pay"),
        "tracking_code": tracking_code,
        "authority": authority,
        "ref_id": ref_id,
        "gateway": "card_transfer",
        "payment_method": "card_transfer",
        "card_number": features.get("card_number", "6037997750024359"),
        "purpose": purpose,
        "target_id": resolved_target_id,
        "target_title": target_title,
        "amount_toman": final_amount,
        "description": description.strip() or target_title,
        "actor_type": actor_type,
        "user_id": user_id,
        "full_name": full_name,
        "mobile": mobile,
        "is_anonymous_public": is_anonymous_public,
        "receipt_image_url": saved["url"],
        "receipt_sha256": analysis["sha256"],
        "receipt_dhash": analysis["dhash"],
        "receipt_analysis": {
            "risk_score": analysis["risk_score"],
            "auto_approved": auto_approved,
            "warnings": analysis["warnings"],
            "width": analysis["width"],
            "height": analysis["height"],
            "edge_density": analysis["edge_density"],
        },
        "verification_mode": "auto_light_verified" if auto_approved else "manual_review_required",
        "status": pay_status,
        "admin_note": "",
        "created_at": now,
        "verified_at": now if auto_approved else None,
    }
    db.payments.insert_one(payment_doc)

    if purpose == "event":
        db.event_registrations.update_one({"id": resolved_target_id}, {"$set": {"payment_id": payment_doc["id"]}})

    if auto_approved:
        _credit_payment_target(db, payment_doc)

    return {
        "payment": _clean_doc(payment_doc),
        "auto_approved": auto_approved,
        "message": (
            "تصویر فیش با موفقیت بررسی و تایید شد؛ مبلغ به صورت خودکار به پویش/رویداد اضافه گردید."
            if auto_approved
            else "تصویر فیش ثبت شد اما به دلیل هشدار کنترل اولیه در صف تایید مدیر قرار گرفت."
        ),
    }


def admin_review_card_payment(
    db: Database,
    payment_id: str,
    req: CardPaymentReviewRequest,
) -> Dict[str, Any]:
    payment = db.payments.find_one({"id": payment_id})
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="تراکنش یافت نشد.")

    if payment["status"] == "paid" and req.decision == "approve":
        return _clean_doc(payment)

    now = utc_now().isoformat()
    if req.decision == "approve":
        db.payments.update_one(
            {"id": payment_id},
            {
                "$set": {
                    "status": "paid",
                    "verification_mode": "admin_approved",
                    "admin_note": req.admin_note.strip(),
                    "ref_id": payment.get("ref_id") or f"ADM-{uuid.uuid4().hex[:8].upper()}",
                    "verified_at": now,
                }
            },
        )
        _credit_payment_target(db, payment)
    else:
        db.payments.update_one(
            {"id": payment_id},
            {
                "$set": {
                    "status": "failed",
                    "verification_mode": "admin_rejected",
                    "admin_note": req.admin_note.strip(),
                    "verified_at": now,
                }
            },
        )

    updated = db.payments.find_one({"id": payment_id})
    assert updated is not None
    return _clean_doc(updated)


def record_cash_payment(
    db: Database,
    req: CashPaymentCreateRequest,
    admin: Dict[str, Any],
) -> Dict[str, Any]:
    """Record a cash donation or in-person payment at the mosque and credit its target."""
    target_id, target_title, amount_toman, _ = _resolve_payment_target(
        db=db,
        purpose=req.purpose,
        target_id=req.target_id,
        requested_amount=req.amount_toman,
        allow_guest_global=True,
    )
    now = utc_now().isoformat()
    effective_time = f"{req.payment_date}T12:00:00+00:00" if getattr(req, "payment_date", None) else now
    tracking_code = f"NDY-CSH-{uuid.uuid4().hex[:8].upper()}"
    ref_id = req.receipt_number.strip() or f"CASH-{uuid.uuid4().hex[:6].upper()}"
    donor_name = req.donor_name.strip() or "خیر محترم (پرداخت حضوری)"

    matched_user = db.users.find_one({"mobile": req.donor_mobile}) if req.donor_mobile else None
    payment_doc = {
        "id": new_id("pay"),
        "tracking_code": tracking_code,
        "authority": f"CASH-{uuid.uuid4().hex[:10].upper()}",
        "ref_id": ref_id,
        "gateway": "cash",
        "payment_method": "cash",
        "purpose": req.purpose,
        "target_id": target_id,
        "target_title": target_title,
        "amount_toman": amount_toman,
        "description": req.description.strip() or f"پرداخت نقدی حضوری — {target_title}",
        "actor_type": "user" if matched_user else "guest",
        "user_id": matched_user["id"] if matched_user else None,
        "full_name": donor_name,
        "mobile": req.donor_mobile or "حضوری",
        "is_anonymous_public": req.is_anonymous_public,
        "verification_mode": "admin_cash_recorded",
        "recorded_by_admin": admin.get("username", ""),
        "status": "paid",
        "admin_note": req.description.strip(),
        "created_at": effective_time,
        "verified_at": effective_time,
    }
    db.payments.insert_one(payment_doc)

    if req.purpose == "event":
        db.event_registrations.update_one({"id": target_id}, {"$set": {"payment_id": payment_doc["id"]}})

    _credit_payment_target(db, payment_doc)
    return _clean_doc(payment_doc)
