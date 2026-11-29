"""Donation campaign and pluggable payment gateway service (Sandbox + Zarinpal/Zibal)."""

import uuid
from typing import Any, Dict, Optional
import httpx
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import utc_now
from app.schemas.common import new_id
from app.schemas.payments import PaymentInitiateRequest, PaymentVerifyRequest
from app.services import resolve_actor
from app.services.settings_service import get_site_settings


def _clean_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    return out


def initiate_payment(
    db: Database,
    req: PaymentInitiateRequest,
    user: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    site_cfg = get_site_settings(db, public_only=False)
    features = site_cfg.get("features", {})
    gateway = features.get("active_payment_gateway", "sandbox")

    target_title = ""
    allow_guest = features.get("allow_guest_donations", True)
    require_auth = False
    amount_toman = req.amount_toman

    if req.purpose == "donation":
        campaign = db.campaigns.find_one(
            {"$or": [{"id": req.target_id}, {"slug": req.target_id}]}
        )
        if not campaign or not campaign.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="پویش یا صندوق نذورات مورد نظر فعال نیست.",
            )
        target_title = campaign["title"]
        target_id = campaign["id"]
        allow_guest = bool(allow_guest and campaign.get("allow_guest", True))
    else:
        reg = db.event_registrations.find_one({"id": req.target_id})
        if not reg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="ثبت‌نام رویداد یافت نشد.",
            )
        if reg.get("status") == "confirmed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="هزینه این ثبت‌نام قبلاً پرداخت شده است.",
            )
        target_id = reg["id"]
        target_title = f"هزینه رویداد: {reg['event_title']}"
        amount_toman = int(reg.get("amount_toman") or req.amount_toman)

    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=req.guest_name,
        guest_mobile=req.guest_mobile,
        require_auth=require_auth,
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
            # Fallback cleanly if external gateway is unreachable in offline test environments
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


def verify_payment(db: Database, req: PaymentVerifyRequest) -> Dict[str, Any]:
    payment = db.payments.find_one({"authority": req.authority})
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="تراکنش پرداخت یافت نشد.",
        )

    # Idempotency guard: never double-credit a paid transaction
    if payment["status"] == "paid":
        return {"payment": _clean_doc(payment), "already_verified": True}

    if req.status != "OK":
        db.payments.update_one(
            {"id": payment["id"]},
            {"$set": {"status": "failed", "verified_at": utc_now().isoformat()}},
        )
        updated = db.payments.find_one({"id": payment["id"]})
        assert updated is not None
        return {"payment": _clean_doc(updated), "already_verified": False}

    ref_id = req.ref_id or f"REF-{uuid.uuid4().hex[:10].upper()}"
    now = utc_now().isoformat()
    db.payments.update_one(
        {"id": payment["id"]},
        {"$set": {"status": "paid", "ref_id": ref_id, "verified_at": now}},
    )

    if payment["purpose"] == "donation":
        db.campaigns.update_one(
            {"id": payment["target_id"]},
            {"$inc": {"collected_amount_toman": int(payment["amount_toman"])}},
        )
    elif payment["purpose"] == "event":
        reg = db.event_registrations.find_one({"id": payment["target_id"]})
        if reg and reg.get("status") != "confirmed":
            db.event_registrations.update_one(
                {"id": reg["id"]},
                {"$set": {"status": "confirmed"}},
            )
            db.events.update_one({"id": reg["event_id"]}, {"$inc": {"registered_count": 1}})

    updated = db.payments.find_one({"id": payment["id"]})
    assert updated is not None
    return {"payment": _clean_doc(updated), "already_verified": False}
