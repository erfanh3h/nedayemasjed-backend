"""Event management, custom form validation, and logged-in/guest registration logic."""

import uuid
from typing import Any, Dict, Optional
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.security import utc_now
from app.schemas.common import new_id, slugify_text
from app.schemas.events import EventCreate, EventRegistrationRequest, EventUpdate
from app.services import resolve_actor
from app.services.settings_service import get_site_settings
from app.utils.jalali import parse_deadline_to_utc


def _clean_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    return out


def is_registration_deadline_passed(event: Dict[str, Any], now: Optional[Any] = None) -> bool:
    deadline_raw = event.get("registration_deadline")
    if not deadline_raw or not str(deadline_raw).strip():
        return False
    deadline_utc = parse_deadline_to_utc(deadline_raw)
    if deadline_utc is None:
        return False
    current = now if now is not None else utc_now()
    # utc_now() returns a naive datetime; ensure deadline is also naive UTC for comparison
    if deadline_utc.tzinfo is not None:
        from datetime import timezone as _tz
        deadline_utc = deadline_utc.astimezone(_tz.utc).replace(tzinfo=None)
    return current > deadline_utc


def enrich_event_status(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = _clean_doc(doc)
    out["is_registration_expired"] = is_registration_deadline_passed(out)
    return out


def _unique_slug(db: Database, collection_name: str, desired_slug: str, exclude_id: Optional[str] = None) -> str:
    slug = desired_slug
    counter = 1
    while True:
        query: Dict[str, Any] = {"slug": slug}
        if exclude_id:
            query["id"] = {"$ne": exclude_id}
        if not db[collection_name].find_one(query):
            return slug
        counter += 1
        slug = f"{desired_slug}-{counter}"


def create_event(db: Database, req: EventCreate) -> Dict[str, Any]:
    now = utc_now().isoformat()
    base_slug = req.slug.strip() if req.slug else slugify_text(req.title, "event")
    slug = _unique_slug(db, "events", base_slug)
    doc = req.model_dump()
    doc["id"] = new_id("evt")
    doc["slug"] = slug
    doc["registered_count"] = 0
    doc["created_at"] = now
    doc["updated_at"] = now
    db.events.insert_one(doc)
    return _clean_doc(doc)


def update_event(db: Database, event_id: str, req: EventUpdate) -> Dict[str, Any]:
    event = db.events.find_one({"id": event_id})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    if "slug" in updates and updates["slug"]:
        updates["slug"] = _unique_slug(db, "events", updates["slug"].strip(), exclude_id=event_id)
    updates["updated_at"] = utc_now().isoformat()
    db.events.update_one({"id": event_id}, {"$set": updates})
    updated = db.events.find_one({"id": event_id})
    assert updated is not None
    return _clean_doc(updated)


def register_for_event(
    db: Database,
    event_id_or_slug: str,
    req: EventRegistrationRequest,
    user: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    event = db.events.find_one({"$or": [{"id": event_id_or_slug}, {"slug": event_id_or_slug}]})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد مورد نظر یافت نشد.")

    if event.get("status") != "published":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ثبت‌نام برای این رویداد فعال نیست.")

    if is_registration_deadline_passed(event):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="مهلت ثبت‌نام این رویداد به پایان رسیده است.",
        )

    capacity = int(event.get("capacity", 0) or 0)
    if capacity > 0 and int(event.get("registered_count", 0)) >= capacity:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="ظرفیت این رویداد تکمیل شده است.")

    site_cfg = get_site_settings(db, public_only=False)
    allow_guest_global = site_cfg.get("features", {}).get("allow_guest_event_registration", True)

    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=req.guest_name,
        guest_mobile=req.guest_mobile,
        require_auth=bool(event.get("requires_auth", False)),
        allow_guest=bool(allow_guest_global),
    )

    # Prevent duplicate active registration by same mobile for the same event
    existing = db.event_registrations.find_one(
        {
            "event_id": event["id"],
            "mobile": mobile,
            "status": {"$in": ["confirmed", "checked_in", "pending_payment"]},
        }
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="شما قبلاً با این شماره موبایل در این رویداد ثبت‌نام کرده‌اید.",
        )

    # Validate dynamic custom fields configured by admin
    validated_answers: Dict[str, Any] = {}
    for field in event.get("custom_fields", []):
        fname = field["name"]
        val = req.answers.get(fname)
        if field.get("required") and (val is None or str(val).strip() == ""):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"فیلد «{field['label']}» الزامی است.",
            )
        if val is not None:
            validated_answers[fname] = val

    is_paid_event = bool(event.get("is_paid", False)) and int(event.get("price_toman", 0) or 0) > 0
    reg_status = "pending_payment" if is_paid_event else "confirmed"
    tracking_code = f"NDY-EV-{uuid.uuid4().hex[:8].upper()}"

    reg_doc = {
        "id": new_id("reg"),
        "tracking_code": tracking_code,
        "event_id": event["id"],
        "event_title": event["title"],
        "event_slug": event["slug"],
        "actor_type": actor_type,
        "user_id": user_id,
        "full_name": full_name,
        "mobile": mobile,
        "note": req.note.strip(),
        "answers": validated_answers,
        "status": reg_status,
        "is_paid": is_paid_event,
        "amount_toman": int(event.get("price_toman", 0) or 0) if is_paid_event else 0,
        "payment_id": None,
        "created_at": utc_now().isoformat(),
    }
    db.event_registrations.insert_one(reg_doc)

    if reg_status == "confirmed":
        db.events.update_one({"id": event["id"]}, {"$inc": {"registered_count": 1}})

    return {
        "registration": _clean_doc(reg_doc),
        "requires_payment": is_paid_event,
    }
