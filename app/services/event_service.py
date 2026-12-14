"""Event management, custom form validation, and logged-in/guest registration logic."""

import hashlib
import uuid
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.security import utc_now
from app.schemas.common import new_id, slugify_text
from app.schemas.events import EventCreate, EventRegistrationRequest, EventUpdate, PollVoteRequest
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


def build_guest_fingerprint(ip: str, user_agent: str) -> str:
    raw = f"{ip or 'unknown'}|{user_agent or 'unknown'}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _resolve_voter_key(
    user: Optional[Dict[str, Any]],
    voter_token: Optional[str] = None,
    guest_fingerprint: Optional[str] = None,
) -> Optional[str]:
    if user:
        return f"user:{user['id']}"
    if voter_token and voter_token.strip():
        return f"token:{voter_token.strip()}"
    if guest_fingerprint:
        return f"fp:{guest_fingerprint}"
    return None


def _normalize_poll_options(raw_options: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    normalized: List[Dict[str, str]] = []
    seen_ids: set[str] = set()
    for opt in raw_options:
        text = str(opt.get("text", "")).strip()
        if not text:
            continue
        opt_id = str(opt.get("id") or "").strip() or new_id("opt")
        while opt_id in seen_ids:
            opt_id = new_id("opt")
        seen_ids.add(opt_id)
        normalized.append({"id": opt_id, "text": text})
    return normalized


def enrich_event_status(
    doc: Dict[str, Any],
    db: Optional[Database] = None,
    user: Optional[Dict[str, Any]] = None,
    voter_token: Optional[str] = None,
    guest_fingerprint: Optional[str] = None,
    include_hidden_results: bool = False,
) -> Dict[str, Any]:
    out = _clean_doc(doc)
    out["is_registration_expired"] = is_registration_deadline_passed(out)
    out.setdefault("event_type", "registration")
    out.setdefault("tags", [])
    out.setdefault("poll_question", "")
    out.setdefault("poll_options", [])
    out.setdefault("poll_allow_multiple", False)
    out.setdefault("poll_show_results", True)
    out.setdefault("poll_total_votes", 0)

    if out["event_type"] == "poll" and db is not None:
        votes = list(db.event_poll_votes.find({"event_id": out["id"]}))
        total_votes = len(votes)
        out["poll_total_votes"] = total_votes

        counts: Dict[str, int] = {opt["id"]: 0 for opt in out["poll_options"]}
        for v in votes:
            for oid in v.get("option_ids", []):
                if oid in counts:
                    counts[oid] += 1

        show_counts = bool(out.get("poll_show_results", True)) or include_hidden_results
        poll_results = []
        for opt in out["poll_options"]:
            oid = opt["id"]
            c = counts.get(oid, 0)
            pct = round((c / total_votes) * 100, 1) if total_votes > 0 else 0.0
            poll_results.append(
                {
                    "id": oid,
                    "text": opt["text"],
                    "votes_count": c if show_counts else None,
                    "percentage": pct if show_counts else None,
                }
            )
        out["poll_results"] = poll_results

        voter_key = _resolve_voter_key(user, voter_token=voter_token, guest_fingerprint=guest_fingerprint)
        user_voted: List[str] = []
        if voter_key:
            existing_vote = db.event_poll_votes.find_one({"event_id": out["id"], "voter_key": voter_key})
            if existing_vote:
                user_voted = list(existing_vote.get("option_ids", []))
        out["user_voted_option_ids"] = user_voted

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
    doc = req.model_dump()
    if doc.get("event_type") == "poll":
        q = (doc.get("poll_question") or "").strip()
        t = (doc.get("title") or "").strip()
        if not q and not t:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="متن سوال نظرسنجی الزامی است.",
            )
        doc["poll_question"] = q or t
        doc["title"] = (t or q)[:200]
        options = _normalize_poll_options(doc.get("poll_options", []))
        if len(options) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="نظرسنجی باید حداقل ۲ گزینه معتبر داشته باشد.",
            )
        doc["poll_options"] = options
        doc["capacity"] = 0
        doc["is_paid"] = False
        doc["price_toman"] = 0
        doc["custom_fields"] = []
        if doc.get("action_label") == "ثبت‌نام در رویداد":
            doc["action_label"] = "شرکت در نظرسنجی"
    else:
        doc["event_type"] = "registration"
        if len((doc.get("title") or "").strip()) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="عنوان رویداد باید حداقل ۲ کاراکتر باشد.",
            )
        if len((doc.get("start_at") or "").strip()) < 4:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="زمان شروع رویداد الزامی است.",
            )
        if not (doc.get("location") or "").strip():
            doc["location"] = "صحن اصلی مسجد"
        doc["poll_options"] = _normalize_poll_options(doc.get("poll_options", []))

    base_slug = req.slug.strip() if req.slug else slugify_text(doc["title"], "poll" if doc["event_type"] == "poll" else "event")
    slug = _unique_slug(db, "events", base_slug)
    doc["id"] = new_id("evt")
    doc["slug"] = slug
    doc["registered_count"] = 0
    doc["poll_total_votes"] = 0
    doc["created_at"] = now
    doc["updated_at"] = now
    db.events.insert_one(doc)
    return enrich_event_status(doc, db=db, include_hidden_results=True)


def update_event(db: Database, event_id: str, req: EventUpdate) -> Dict[str, Any]:
    event = db.events.find_one({"id": event_id})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    if "slug" in updates and updates["slug"]:
        updates["slug"] = _unique_slug(db, "events", updates["slug"].strip(), exclude_id=event_id)

    effective_type = updates.get("event_type", event.get("event_type", "registration"))
    if "poll_options" in updates and updates["poll_options"] is not None:
        updates["poll_options"] = _normalize_poll_options(updates["poll_options"])

    if effective_type == "poll":
        effective_q = (updates.get("poll_question", event.get("poll_question", "")) or "").strip()
        effective_t = (updates.get("title", event.get("title", "")) or "").strip()
        if not effective_q and not effective_t:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="متن سوال نظرسنجی الزامی است.",
            )
        if "title" in updates and not effective_t:
            updates["title"] = effective_q[:200]
        if "poll_question" in updates and not effective_q:
            updates["poll_question"] = effective_t
        effective_options = updates.get("poll_options", event.get("poll_options", []))
        if len(effective_options) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="نظرسنجی باید حداقل ۲ گزینه معتبر داشته باشد.",
            )
        updates["capacity"] = 0
        updates["is_paid"] = False
        updates["price_toman"] = 0
        updates["custom_fields"] = []

    updates["updated_at"] = utc_now().isoformat()
    db.events.update_one({"id": event_id}, {"$set": updates})
    updated = db.events.find_one({"id": event_id})
    assert updated is not None
    return enrich_event_status(updated, db=db, include_hidden_results=True)


def register_for_event(
    db: Database,
    event_id_or_slug: str,
    req: EventRegistrationRequest,
    user: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    event = db.events.find_one({"$or": [{"id": event_id_or_slug}, {"slug": event_id_or_slug}]})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد مورد نظر یافت نشد.")

    if event.get("event_type", "registration") == "poll":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="این مورد از نوع نظرسنجی است و امکان ثبت‌نام ندارد.",
        )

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


def vote_poll(
    db: Database,
    event_id_or_slug: str,
    req: PollVoteRequest,
    user: Optional[Dict[str, Any]],
    guest_fingerprint: Optional[str] = None,
) -> Dict[str, Any]:
    event = db.events.find_one({"$or": [{"id": event_id_or_slug}, {"slug": event_id_or_slug}]})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="نظرسنجی مورد نظر یافت نشد.")

    if event.get("event_type", "registration") != "poll":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="این رویداد از نوع نظرسنجی نیست.")

    if event.get("status") != "published":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="این نظرسنجی در حال حاضر فعال نیست.")

    if is_registration_deadline_passed(event):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="مهلت شرکت در این نظرسنجی به پایان رسیده است.",
        )

    if bool(event.get("requires_auth", False)) and user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="برای شرکت در این نظرسنجی باید وارد حساب کاربری شوید.",
        )

    # Deduplicate selected options while preserving order
    option_ids = list(dict.fromkeys([str(oid).strip() for oid in req.option_ids if str(oid).strip()]))
    if not option_ids:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="لطفاً حداقل یک گزینه انتخاب کنید.")

    if not bool(event.get("poll_allow_multiple", False)) and len(option_ids) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="در این نظرسنجی فقط می‌توانید یک گزینه را انتخاب کنید.",
        )

    valid_option_ids = {opt["id"] for opt in event.get("poll_options", [])}
    if any(oid not in valid_option_ids for oid in option_ids):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="گزینه انتخاب‌شده معتبر نیست.")

    voter_key = _resolve_voter_key(user, voter_token=req.voter_token, guest_fingerprint=guest_fingerprint)
    if not voter_key:
        voter_key = f"anon:{new_id('v')}"

    existing = db.event_poll_votes.find_one({"event_id": event["id"], "voter_key": voter_key})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="شما قبلاً در این نظرسنجی شرکت کرده‌اید.",
        )

    vote_doc = {
        "id": new_id("vote"),
        "event_id": event["id"],
        "event_title": event["title"],
        "actor_type": "user" if user else "guest",
        "user_id": user["id"] if user else None,
        "voter_name": user.get("full_name", "کاربر عضو") if user else "مهمان",
        "voter_mobile": user.get("mobile", "") if user else "",
        "voter_key": voter_key,
        "option_ids": option_ids,
        "created_at": utc_now().isoformat(),
    }
    db.event_poll_votes.insert_one(vote_doc)
    db.events.update_one({"id": event["id"]}, {"$inc": {"poll_total_votes": 1}})

    updated = db.events.find_one({"id": event["id"]})
    assert updated is not None
    return enrich_event_status(
        updated,
        db=db,
        user=user,
        voter_token=req.voter_token,
        guest_fingerprint=guest_fingerprint,
    )
