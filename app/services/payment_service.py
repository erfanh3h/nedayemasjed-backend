"""Donation campaign, direct gateway, and card-to-card receipt payment service."""

from datetime import timedelta
import threading
import uuid
from typing import Any, Dict, Literal, Optional, Tuple

import httpx
from fastapi import HTTPException, UploadFile, status
from pymongo import ReturnDocument
from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import utc_now
from app.schemas.common import new_id
from app.schemas.payments import (
    CardPaymentEditRequest,
    CardPaymentReviewRequest,
    CashPaymentCreateRequest,
    PaymentInitiateRequest,
    PaymentVerifyRequest,
)
from app.services import resolve_actor
from app.services.media_service import save_public_upload_bytes
from app.services.receipt_analyzer import analyze_receipt_image
from app.services.settings_service import get_site_settings

GATEWAY_RESERVATION_TTL_MINUTES = 30

_CAMPAIGN_LOCKS_GUARD = threading.Lock()
_CAMPAIGN_LOCKS: Dict[str, threading.Lock] = {}


def _get_campaign_lock(campaign_id: str) -> threading.Lock:
    with _CAMPAIGN_LOCKS_GUARD:
        lock = _CAMPAIGN_LOCKS.get(campaign_id)
        if lock is None:
            lock = threading.Lock()
            _CAMPAIGN_LOCKS[campaign_id] = lock
        return lock


def _clean_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    return out


def _format_toman_fa(amount: int) -> str:
    return f"{int(amount):,}".translate(str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬"))


def enrich_campaign_capacity(campaign: Dict[str, Any]) -> Dict[str, Any]:
    """Attach computed capacity fields (is_unlimited, reserved, remaining, is_completed) to a campaign doc."""
    out = _clean_doc(campaign)
    raw_goal = max(0, int(out.get("goal_amount_toman") or 0))
    is_unlimited = bool(out.get("is_unlimited")) or raw_goal <= 0
    goal = 0 if is_unlimited else raw_goal
    collected = max(0, int(out.get("collected_amount_toman") or 0))
    reserved = max(0, int(out.get("reserved_amount_toman") or 0))
    out["is_unlimited"] = is_unlimited
    out.setdefault("tags", [])
    out["goal_amount_toman"] = goal
    out["collected_amount_toman"] = collected
    out["reserved_amount_toman"] = reserved
    if not is_unlimited and goal > 0:
        remaining = max(0, goal - collected - reserved)
        out["remaining_amount_toman"] = remaining
        out["is_completed"] = remaining == 0
    else:
        out["remaining_amount_toman"] = None
        out["is_completed"] = False
    return out


def release_expired_gateway_reservations(
    db: Database,
    campaign_id: Optional[str] = None,
) -> int:
    """Release reserved capacity from abandoned gateway payments older than TTL."""
    cutoff = (utc_now() - timedelta(minutes=GATEWAY_RESERVATION_TTL_MINUTES)).isoformat()
    query: Dict[str, Any] = {
        "purpose": "donation",
        "payment_method": "gateway",
        "status": "pending",
        "campaign_reserved": True,
        "created_at": {"$lt": cutoff},
    }
    if campaign_id:
        query["target_id"] = campaign_id

    released_count = 0
    candidates = list(db.payments.find(query, {"id": 1, "target_id": 1, "amount_toman": 1}))
    now = utc_now().isoformat()
    for cand in candidates:
        # Atomically claim this expired payment so concurrent cleanups never double-release.
        flipped = db.payments.find_one_and_update(
            {
                "id": cand["id"],
                "status": "pending",
                "campaign_reserved": True,
            },
            {
                "$set": {
                    "status": "expired",
                    "campaign_reserved": False,
                    "verified_at": now,
                }
            },
            return_document=ReturnDocument.BEFORE,
        )
        if flipped:
            _release_campaign_amount(
                db=db,
                campaign_id=flipped["target_id"],
                amount_toman=int(flipped.get("amount_toman") or 0),
                field="reserved_amount_toman",
            )
            released_count += 1
    return released_count


def _release_campaign_amount(
    db: Database,
    campaign_id: str,
    amount_toman: int,
    field: str,
) -> None:
    """Safely decrement collected_amount_toman or reserved_amount_toman, clamped >= 0."""
    amt = max(0, int(amount_toman))
    if amt <= 0 or field not in ("collected_amount_toman", "reserved_amount_toman"):
        return
    with _get_campaign_lock(campaign_id):
        db.campaigns.update_one({"id": campaign_id}, {"$inc": {field: -amt}})
        # Clamp negative drift to 0 defensively
        db.campaigns.update_one({"id": campaign_id, field: {"$lt": 0}}, {"$set": {field: 0}})


def _raise_campaign_cap_error(db: Database, campaign_id: str, requested_amount: int) -> None:
    """Inspect current campaign state and raise an informative 409 Conflict error."""
    camp = db.campaigns.find_one({"id": campaign_id})
    if not camp or not camp.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="پویش یا صندوق نذورات مورد نظر فعال نیست.",
        )
    goal = max(0, int(camp.get("goal_amount_toman") or 0))
    collected = max(0, int(camp.get("collected_amount_toman") or 0))
    reserved = max(0, int(camp.get("reserved_amount_toman") or 0))
    remaining = max(0, goal - collected - reserved) if goal > 0 else requested_amount
    if remaining <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="سقف مبلغ این پویش تکمیل شده است و امکان ثبت مشارکت جدید برای آن وجود ندارد.",
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"مبلغ واردشده بیشتر از ظرفیت باقیمانده پویش است. "
            f"حداکثر مبلغ قابل واریز برای تکمیل این پویش {_format_toman_fa(remaining)} تومان می‌باشد."
        ),
    )


def _precheck_campaign_capacity(db: Database, campaign_id: str, amount_toman: int) -> None:
    """Fast pre-check before reading/saving receipt files; atomic claim still enforces final cap."""
    release_expired_gateway_reservations(db, campaign_id=campaign_id)
    camp = db.campaigns.find_one({"id": campaign_id})
    if not camp or not camp.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="پویش یا صندوق نذورات مورد نظر فعال نیست.",
        )
    if bool(camp.get("is_unlimited")):
        return
    goal = max(0, int(camp.get("goal_amount_toman") or 0))
    if goal <= 0:
        return
    collected = max(0, int(camp.get("collected_amount_toman") or 0))
    reserved = max(0, int(camp.get("reserved_amount_toman") or 0))
    remaining = max(0, goal - collected - reserved)
    if remaining <= 0 or amount_toman > remaining:
        _raise_campaign_cap_error(db, campaign_id, amount_toman)


def _atomic_claim_campaign_capacity(
    db: Database,
    campaign_id: str,
    amount_toman: int,
    mode: str,
) -> Dict[str, Any]:
    """
    Atomically claim capacity on a donation campaign so concurrent requests can NEVER
    push collected_amount_toman + reserved_amount_toman above goal_amount_toman.

    Uses MongoDB single-document atomic conditional $expr filter (safe across multiple
    uvicorn workers/containers on standalone MongoDB) PLUS an in-process lock fallback
    for mock/unit test engines that do not evaluate $expr inside find_one_and_update.
    """
    if mode not in ("credit", "reserve"):
        raise ValueError("mode must be 'credit' or 'reserve'")
    inc_field = "collected_amount_toman" if mode == "credit" else "reserved_amount_toman"
    amt = int(amount_toman)
    release_expired_gateway_reservations(db, campaign_id=campaign_id)

    atomic_filter: Dict[str, Any] = {
        "id": campaign_id,
        "is_active": {"$ne": False},
        "$or": [
            {"is_unlimited": True},
            {"goal_amount_toman": {"$lte": 0}},
            {"goal_amount_toman": {"$exists": False}},
            {
                "$expr": {
                    "$lte": [
                        {
                            "$add": [
                                {"$ifNull": ["$collected_amount_toman", 0]},
                                {"$ifNull": ["$reserved_amount_toman", 0]},
                                amt,
                            ]
                        },
                        "$goal_amount_toman",
                    ]
                }
            },
        ],
    }

    with _get_campaign_lock(campaign_id):
        try:
            updated = db.campaigns.find_one_and_update(
                atomic_filter,
                {"$inc": {inc_field: amt}},
                return_document=ReturnDocument.AFTER,
            )
        except Exception:
            # Fallback for non-MongoDB test doubles (e.g., mongomock without $expr support)
            # serialized strictly by the per-campaign threading.Lock above.
            camp = db.campaigns.find_one({"id": campaign_id, "is_active": {"$ne": False}})
            if not camp:
                updated = None
            else:
                is_unl = bool(camp.get("is_unlimited"))
                goal = 0 if is_unl else max(0, int(camp.get("goal_amount_toman") or 0))
                collected = max(0, int(camp.get("collected_amount_toman") or 0))
                reserved = max(0, int(camp.get("reserved_amount_toman") or 0))
                if not is_unl and goal > 0 and (collected + reserved + amt) > goal:
                    updated = None
                else:
                    db.campaigns.update_one({"id": campaign_id}, {"$inc": {inc_field: amt}})
                    updated = db.campaigns.find_one({"id": campaign_id})

    if not updated:
        _raise_campaign_cap_error(db, campaign_id, amt)
    return updated


def _promote_reserved_to_collected(
    db: Database,
    campaign_id: str,
    amount_toman: int,
) -> None:
    """Convert an already-reserved amount into collected_amount_toman atomically."""
    amt = max(0, int(amount_toman))
    if amt <= 0:
        return
    with _get_campaign_lock(campaign_id):
        db.campaigns.update_one(
            {"id": campaign_id},
            {"$inc": {"reserved_amount_toman": -amt, "collected_amount_toman": amt}},
        )
        db.campaigns.update_one(
            {"id": campaign_id, "reserved_amount_toman": {"$lt": 0}},
            {"$set": {"reserved_amount_toman": 0}},
        )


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


def _confirm_event_registration(db: Database, registration_id: str) -> None:
    """Atomically transition an event registration to confirmed (prevents double-counting)."""
    flipped = db.event_registrations.find_one_and_update(
        {"id": registration_id, "status": {"$ne": "confirmed"}},
        {"$set": {"status": "confirmed"}},
        return_document=ReturnDocument.BEFORE,
    )
    if flipped:
        db.events.update_one({"id": flipped["event_id"]}, {"$inc": {"registered_count": 1}})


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

    reserved_campaign = False
    if req.purpose == "donation":
        _atomic_claim_campaign_capacity(db, target_id, amount_toman, mode="reserve")
        reserved_campaign = True

    try:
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
            "campaign_reserved": reserved_campaign,
            "status": "pending",
            "created_at": now,
            "verified_at": None,
        }
        db.payments.insert_one(payment_doc)
    except Exception:
        if reserved_campaign:
            _release_campaign_amount(db, target_id, amount_toman, field="reserved_amount_toman")
        raise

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

    now = utc_now().isoformat()
    if req.status != "OK":
        flipped = db.payments.find_one_and_update(
            {"id": payment["id"], "status": "pending"},
            {"$set": {"status": "failed", "campaign_reserved": False, "verified_at": now}},
            return_document=ReturnDocument.BEFORE,
        )
        if flipped and flipped.get("purpose") == "donation" and flipped.get("campaign_reserved"):
            _release_campaign_amount(
                db, flipped["target_id"], int(flipped.get("amount_toman") or 0), field="reserved_amount_toman"
            )
        updated = db.payments.find_one({"id": payment["id"]})
        assert updated is not None
        return {"payment": public_payment_summary(updated), "already_verified": False}

    ref_id = req.ref_id or f"REF-{uuid.uuid4().hex[:10].upper()}"
    # Atomically claim the pending payment so parallel callbacks cannot double-credit.
    prior = db.payments.find_one_and_update(
        {"id": payment["id"], "status": {"$in": ["pending", "expired"]}},
        {"$set": {"status": "paid", "ref_id": ref_id, "campaign_reserved": False, "verified_at": now}},
        return_document=ReturnDocument.BEFORE,
    )
    if not prior:
        latest = db.payments.find_one({"id": payment["id"]})
        assert latest is not None
        return {"payment": public_payment_summary(latest), "already_verified": latest["status"] == "paid"}

    if prior["purpose"] == "donation":
        if prior.get("campaign_reserved"):
            _promote_reserved_to_collected(db, prior["target_id"], int(prior["amount_toman"]))
        else:
            try:
                _atomic_claim_campaign_capacity(db, prior["target_id"], int(prior["amount_toman"]), mode="credit")
            except HTTPException:
                # Roll back payment status if campaign was filled before expired/legacy payment completed
                db.payments.update_one(
                    {"id": prior["id"]},
                    {"$set": {"status": "failed", "admin_note": "سقف پویش پیش از تایید نهایی تکمیل شده بود."}},
                )
                raise
    elif prior["purpose"] == "event":
        _confirm_event_registration(db, prior["target_id"])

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
    """Process card-to-card transfer with anti-fake receipt analysis and atomic campaign cap."""
    site_cfg = get_site_settings(db, public_only=False)
    features = site_cfg.get("features", {})
    if not features.get("enable_card_transfer", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="روش واریز کارت به کارت در حال حاضر غیرفعال است.",
        )
    if amount_toman < 1000 or amount_toman > 500000000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="مبلغ واریزی باید بین ۱,۰۰۰ تا ۵۰۰,۰۰۰,۰۰۰ تومان باشد.",
        )

    resolved_target_id, target_title, final_amount, allow_guest = _resolve_payment_target(
        db=db,
        purpose=purpose,
        target_id=target_id,
        requested_amount=amount_toman,
        allow_guest_global=bool(features.get("allow_guest_donations", True)),
    )

    if purpose == "donation":
        _precheck_campaign_capacity(db, resolved_target_id, final_amount)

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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=analysis["warnings"][0] if analysis["warnings"] else "تصویر فیش معتبر نیست.",
        )
    if analysis["duplicate_type"] in ("exact", "near"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=analysis["warnings"][0],
        )

    auto_approved = bool(analysis["auto_approved"])
    claim_mode = "credit" if auto_approved else "reserve"
    claimed_campaign = False

    # Atomically claim capacity BEFORE inserting payment_doc so concurrent submissions
    # can NEVER push collected_amount_toman + reserved_amount_toman above goal_amount_toman.
    if purpose == "donation":
        _atomic_claim_campaign_capacity(db, resolved_target_id, final_amount, mode=claim_mode)
        claimed_campaign = True

    try:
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
            "campaign_reserved": bool(purpose == "donation" and not auto_approved),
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
    except Exception:
        if claimed_campaign:
            rollback_field = "collected_amount_toman" if claim_mode == "credit" else "reserved_amount_toman"
            _release_campaign_amount(db, resolved_target_id, final_amount, field=rollback_field)
        raise

    if purpose == "event":
        db.event_registrations.update_one({"id": resolved_target_id}, {"$set": {"payment_id": payment_doc["id"]}})
        if auto_approved:
            _confirm_event_registration(db, resolved_target_id)

    return {
        "payment": _clean_doc(payment_doc),
        "auto_approved": auto_approved,
        "message": (
            "تصویر فیش با موفقیت بررسی و تایید شد؛ مبلغ به صورت خودکار به پویش/رویداد اضافه گردید."
            if auto_approved
            else "تصویر فیش ثبت شد اما به دلیل هشدار کنترل اولیه در صف تایید مدیر قرار گرفت."
        ),
    }


def _revert_event_registration_payment(db: Database, reg_id: str) -> None:
    """Revert a confirmed event registration back to pending_payment when its card payment is rejected."""
    reg = db.event_registrations.find_one({"id": reg_id})
    if not reg:
        return
    if reg.get("status") == "confirmed":
        db.event_registrations.update_one(
            {"id": reg_id, "status": "confirmed"},
            {"$set": {"status": "pending_payment"}},
        )
        db.events.update_one({"id": reg["event_id"]}, {"$inc": {"registered_count": -1}})
        db.events.update_one({"id": reg["event_id"], "registered_count": {"$lt": 0}}, {"$set": {"registered_count": 0}})


def admin_edit_card_payment(
    db: Database,
    payment_id: str,
    req: CardPaymentEditRequest,
    admin: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Edit amount, status (paid / pending_review / failed), reference, or admin note
    of a card-to-card payment and atomically synchronize the target campaign's
    collected_amount_toman / reserved_amount_toman.
    """
    payment = db.payments.find_one({"id": payment_id})
    if not payment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="تراکنش یافت نشد.")

    method = str(payment.get("payment_method") or payment.get("gateway") or "")
    if method != "card_transfer":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="ویرایش یا رد دستی فقط برای تراکنش‌های کارت به کارت مجاز است.",
        )

    old_status = str(payment.get("status") or "pending_review")
    new_status = req.status or old_status
    old_amount = int(payment.get("amount_toman") or 0)
    new_amount = int(req.amount_toman) if req.amount_toman is not None else old_amount
    if new_amount < 1000:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="مبلغ باید حداقل ۱٬۰۰۰ تومان باشد.")

    purpose = str(payment.get("purpose") or "donation")
    target_id = str(payment.get("target_id") or "")
    was_reserved = bool(payment.get("campaign_reserved", False))
    now = utc_now().isoformat()

    # Determine campaign accounting state transitions for donations:
    # Old bucket: "collected" if old_status == "paid", "reserved" if (old_status in ("pending_review", "pending") and was_reserved), else "none"
    # New bucket: "collected" if new_status == "paid", "reserved" if new_status == "pending_review", else "none"
    old_bucket = "collected" if old_status == "paid" else ("reserved" if old_status in ("pending_review", "pending") and was_reserved else "none")
    new_bucket = "collected" if new_status == "paid" else ("reserved" if new_status == "pending_review" else "none")

    new_campaign_reserved = new_bucket == "reserved" and purpose == "donation"

    if purpose == "donation" and target_id:
        if old_bucket == new_bucket:
            if old_bucket in ("collected", "reserved") and new_amount != old_amount:
                field = "collected_amount_toman" if old_bucket == "collected" else "reserved_amount_toman"
                mode = "credit" if old_bucket == "collected" else "reserve"
                delta = new_amount - old_amount
                if delta > 0:
                    _atomic_claim_campaign_capacity(db, target_id, delta, mode=mode)
                else:
                    _release_campaign_amount(db, target_id, -delta, field=field)
        elif old_bucket == "collected" and new_bucket == "none":
            # Paid -> Rejected: subtract old_amount from campaign collected_amount_toman
            _release_campaign_amount(db, target_id, old_amount, field="collected_amount_toman")
        elif old_bucket == "reserved" and new_bucket == "none":
            # Pending review -> Rejected: release reserved amount
            _release_campaign_amount(db, target_id, old_amount, field="reserved_amount_toman")
        elif old_bucket == "none" and new_bucket in ("collected", "reserved"):
            # Rejected/unreserved -> Paid or Pending review: atomically claim new_amount
            mode = "credit" if new_bucket == "collected" else "reserve"
            _atomic_claim_campaign_capacity(db, target_id, new_amount, mode=mode)
        elif old_bucket == "reserved" and new_bucket == "collected":
            # Pending review -> Paid (possibly with edited amount!)
            if new_amount > old_amount:
                # Claim extra delta first before promoting old reservation
                _atomic_claim_campaign_capacity(db, target_id, new_amount - old_amount, mode="credit")
                _promote_reserved_to_collected(db, target_id, old_amount)
            else:
                _promote_reserved_to_collected(db, target_id, new_amount)
                if old_amount > new_amount:
                    _release_campaign_amount(db, target_id, old_amount - new_amount, field="reserved_amount_toman")
        elif old_bucket == "collected" and new_bucket == "reserved":
            # Paid -> Pending review
            if new_amount > old_amount:
                _atomic_claim_campaign_capacity(db, target_id, new_amount - old_amount, mode="reserve")
            _release_campaign_amount(db, target_id, old_amount, field="collected_amount_toman")
            credit_res = min(old_amount, new_amount)
            if credit_res > 0:
                with _get_campaign_lock(target_id):
                    db.campaigns.update_one({"id": target_id}, {"$inc": {"reserved_amount_toman": credit_res}})

    # Handle event registration sync if purpose == event
    if purpose == "event" and target_id:
        if old_status != "paid" and new_status == "paid":
            _confirm_event_registration(db, target_id)
        elif old_status == "paid" and new_status == "failed":
            _revert_event_registration_payment(db, target_id)

    update_fields: Dict[str, Any] = {
        "status": new_status,
        "amount_toman": new_amount,
        "campaign_reserved": new_campaign_reserved,
        "updated_at": now,
    }
    if req.admin_note is not None:
        update_fields["admin_note"] = req.admin_note.strip()
    if req.ref_id is not None:
        update_fields["ref_id"] = req.ref_id.strip() or payment.get("ref_id")
    if new_amount != old_amount and "original_amount_toman" not in payment:
        update_fields["original_amount_toman"] = old_amount
    if admin:
        update_fields["edited_by_admin"] = admin.get("username", "")

    if new_status == "paid":
        update_fields["verification_mode"] = "admin_approved" if old_status != "paid" else (
            "admin_edited" if new_amount != old_amount else payment.get("verification_mode", "admin_approved")
        )
        update_fields["ref_id"] = update_fields.get("ref_id") or payment.get("ref_id") or f"ADM-{uuid.uuid4().hex[:8].upper()}"
        update_fields["verified_at"] = payment.get("verified_at") or now
    elif new_status == "failed":
        update_fields["verification_mode"] = "admin_rejected"
        update_fields["verified_at"] = now
    else:
        update_fields["verification_mode"] = "manual_review_required"

    db.payments.update_one({"id": payment_id}, {"$set": update_fields})
    updated = db.payments.find_one({"id": payment_id})
    assert updated is not None
    return _clean_doc(updated)


def admin_review_card_payment(
    db: Database,
    payment_id: str,
    req: CardPaymentReviewRequest,
    admin: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    target_status: Literal["paid", "failed"] = "paid" if req.decision == "approve" else "failed"
    return admin_edit_card_payment(
        db=db,
        payment_id=payment_id,
        req=CardPaymentEditRequest(status=target_status, admin_note=req.admin_note),
        admin=admin,
    )

def record_cash_payment(
    db: Database,
    req: CashPaymentCreateRequest,
    admin: Dict[str, Any],
) -> Dict[str, Any]:
    """Record a cash donation or in-person payment at the mosque and credit its target atomically."""
    target_id, target_title, amount_toman, _ = _resolve_payment_target(
        db=db,
        purpose=req.purpose,
        target_id=req.target_id,
        requested_amount=req.amount_toman,
        allow_guest_global=True,
    )
    claimed_campaign = False
    if req.purpose == "donation":
        _atomic_claim_campaign_capacity(db, target_id, amount_toman, mode="credit")
        claimed_campaign = True

    try:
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
            "campaign_reserved": False,
            "verification_mode": "admin_cash_recorded",
            "recorded_by_admin": admin.get("username", ""),
            "status": "paid",
            "admin_note": req.description.strip(),
            "created_at": effective_time,
            "verified_at": effective_time,
        }
        db.payments.insert_one(payment_doc)
    except Exception:
        if claimed_campaign:
            _release_campaign_amount(db, target_id, amount_toman, field="collected_amount_toman")
        raise

    if req.purpose == "event":
        db.event_registrations.update_one({"id": target_id}, {"$set": {"payment_id": payment_doc["id"]}})
        _confirm_event_registration(db, target_id)

    return _clean_doc(payment_doc)
