"""Public website API routes: settings, highlights, posts, events, campaigns, attachments, media, zikr, and Q&A."""

from datetime import timedelta
import hashlib
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pymongo.database import Database

from app.core.database import get_db
from app.core.security import get_optional_user, utc_now
from app.schemas.common import new_id
from app.schemas.community import ProgramEnrollRequest
from app.schemas.events import EventRegistrationRequest
from app.schemas.qa import FaqAskRequest
from app.schemas.submissions import SubmissionCreate
from app.services import event_service, quran_service, resolve_actor
from app.services.media_service import save_public_upload_bytes
from app.services.settings_service import get_site_settings

router = APIRouter(prefix="/api/public", tags=["Public Website"])


def _clean_list(docs):
    for d in docs:
        d.pop("_id", None)
    return docs


def _select_daily_hadith(db: Database) -> Optional[Dict[str, Any]]:
    """Return pinned daily hadith or deterministically pick a random active one for today (Tehran date)."""
    pinned = db.hadiths.find_one({"is_active": True, "is_pinned_today": True})
    if pinned:
        pinned.pop("_id", None)
        return pinned
    hadiths = _clean_list(list(db.hadiths.find({"is_active": True}).sort([("created_at", 1), ("id", 1)])))
    if not hadiths:
        return None
    tehran_day = (utc_now() + timedelta(hours=3, minutes=30)).strftime("%Y-%m-%d")
    digest = int(hashlib.sha256(tehran_day.encode("utf-8")).hexdigest(), 16)
    return hadiths[digest % len(hadiths)]


def _mask_mobile(mobile: str) -> str:
    m = (mobile or "").strip()
    if len(m) >= 8:
        return f"{m[:4]}***{m[-3:]}"
    return "شماره ثبت‌شده"


def _build_header_highlights(db: Database, settings: Dict[str, Any]) -> List[Dict[str, str]]:
    """Aggregate important posts, events, campaigns, and custom items marked for the main header."""
    highlights: List[Dict[str, str]] = []
    for item in settings.get("header_highlights", []):
        if item.get("enabled", True):
            highlights.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "url": item["url"],
                    "badge": item.get("badge") or "ویژه",
                }
            )
    for evt in db.events.find({"status": "published", "show_in_header": True}).limit(4):
        highlights.append(
            {
                "id": evt["id"],
                "title": evt["title"],
                "url": f"/events/{evt['slug']}",
                "badge": "رویداد مهم",
            }
        )
    for post in db.posts.find({"is_published": True, "show_in_header": True}).limit(4):
        highlights.append(
            {
                "id": post["id"],
                "title": post["title"],
                "url": f"/news/{post['slug']}",
                "badge": "خبر ویژه",
            }
        )
    for camp in db.campaigns.find({"is_active": True, "show_in_header": True}).limit(3):
        highlights.append(
            {
                "id": camp["id"],
                "title": camp["title"],
                "url": f"/donations?campaign={camp['slug']}",
                "badge": "پویش فوری",
            }
        )
    return highlights


@router.get("/settings")
def public_settings(db: Database = Depends(get_db)):
    settings = get_site_settings(db, public_only=True)
    settings["resolved_header_highlights"] = _build_header_highlights(db, settings)
    return settings


@router.get("/home")
def public_home_bundle(db: Database = Depends(get_db)):
    """Single aggregated payload for fast public homepage rendering."""
    settings = get_site_settings(db, public_only=True)
    header_highlights = _build_header_highlights(db, settings)
    settings["resolved_header_highlights"] = header_highlights

    posts = _clean_list(
        list(
            db.posts.find({"is_published": True})
            .sort([("is_pinned", -1), ("created_at", -1)])
            .limit(8)
        )
    )
    events = _clean_list(
        list(
            db.events.find({"status": "published"})
            .sort([("is_featured", -1), ("created_at", -1)])
            .limit(8)
        )
    )
    campaigns = _clean_list(
        list(
            db.campaigns.find({"is_active": True})
            .sort([("is_featured", -1), ("created_at", -1)])
            .limit(6)
        )
    )
    media = _clean_list(
        list(
            db.media_files.find({"is_public_gallery": True})
            .sort("created_at", -1)
            .limit(8)
        )
    )
    faqs = _clean_list(
        list(
            db.faqs.find({"is_published": True})
            .sort([("is_featured", -1), ("created_at", -1)])
            .limit(6)
        )
    )
    figures = _clean_list(
        list(
            db.mosque_figures.find({"is_active": True, "show_on_home": True})
            .sort("order", 1)
            .limit(8)
        )
    )
    daily_hadith = _select_daily_hadith(db)
    zikr_doc = db.zikr_stats.find_one({"key": "global_salavat"}) or {"count": 0}
    return {
        "settings": settings,
        "header_highlights": header_highlights,
        "posts": posts,
        "events": events,
        "campaigns": campaigns,
        "media": media,
        "faqs": faqs,
        "figures": figures,
        "daily_hadith": daily_hadith,
        "zikr_count": int(zikr_doc.get("count", 0)),
    }


@router.get("/figures")
def list_public_figures(db: Database = Depends(get_db)):
    items = _clean_list(list(db.mosque_figures.find({"is_active": True}).sort("order", 1)))
    return {"items": items}


@router.get("/youth")
def get_public_youth_hub(category: Optional[str] = None, db: Database = Depends(get_db)):
    settings = get_site_settings(db, public_only=True)
    query: Dict[str, Any] = {"is_active": True}
    if category:
        query["category"] = category
    programs = _clean_list(list(db.youth_programs.find(query).sort("order", 1)))
    youth_events = _clean_list(
        list(
            db.events.find({"status": "published", "category": {"$in": ["camp", "class", "volunteer"]}})
            .sort("created_at", -1)
            .limit(6)
        )
    )
    return {
        "config": {
            "enabled": settings.get("features", {}).get("youth_enabled", True),
            "title": settings.get("features", {}).get("youth_title", "باشگاه نوجوانان"),
            "subtitle": settings.get("features", {}).get("youth_subtitle", ""),
            "age_range": settings.get("features", {}).get("youth_age_range", "۱۲ تا ۱۸ سال"),
        },
        "programs": programs,
        "events": youth_events,
    }


@router.get("/basij")
def get_public_basij_hub(category: Optional[str] = None, db: Database = Depends(get_db)):
    settings = get_site_settings(db, public_only=True)
    query: Dict[str, Any] = {"is_active": True}
    if category:
        query["category"] = category
    programs = _clean_list(list(db.basij_programs.find(query).sort("order", 1)))
    basij_events = _clean_list(
        list(
            db.events.find({"status": "published", "category": {"$in": ["volunteer", "camp", "conference"]}})
            .sort("created_at", -1)
            .limit(6)
        )
    )
    basij_campaigns = _clean_list(
        list(db.campaigns.find({"is_active": True}).sort("created_at", -1).limit(3))
    )
    return {
        "config": {
            "enabled": settings.get("features", {}).get("basij_enabled", True),
            "title": settings.get("features", {}).get("basij_title", "پایگاه مقاومت بسیج مسجد"),
            "subtitle": settings.get("features", {}).get("basij_subtitle", ""),
        },
        "programs": programs,
        "events": basij_events,
        "campaigns": basij_campaigns,
    }


@router.post("/programs/{kind}/{program_id}/enroll")
def enroll_in_program(
    kind: str,
    program_id: str,
    req: ProgramEnrollRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    """Enroll a member or guest into a Youth or Basij program and optionally link membership."""
    if kind not in ("youth", "basij"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="نوع برنامه نامعتبر است.")

    collection = db.youth_programs if kind == "youth" else db.basij_programs
    program = collection.find_one({"id": program_id, "is_active": True})
    if not program:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="برنامه مورد نظر یافت نشد.")

    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=req.guest_name,
        guest_mobile=req.guest_mobile,
        require_auth=False,
        allow_guest=True,
    )

    existing = db.program_enrollments.find_one(
        {"kind": kind, "program_id": program_id, "mobile": mobile}
    )
    if existing:
        existing.pop("_id", None)
        return {"enrollment": existing, "already_enrolled": True}

    doc = {
        "id": new_id("enr"),
        "tracking_code": f"NDY-{kind.upper()[:3]}-{new_id('')[:6].upper()}",
        "kind": kind,
        "program_id": program_id,
        "program_title": program["title"],
        "actor_type": actor_type,
        "user_id": user_id,
        "full_name": full_name,
        "mobile": mobile,
        "note": req.note.strip(),
        "created_at": utc_now().isoformat(),
    }
    db.program_enrollments.insert_one(doc)
    doc.pop("_id", None)

    # Optionally update relational membership flag on logged-in user (never mandatory)
    if user_id and req.opt_in_membership:
        field_name = "is_youth_member" if kind == "youth" else "is_basij_member"
        db.users.update_one({"id": user_id}, {"$set": {field_name: True, "updated_at": utc_now().isoformat()}})

    return {"enrollment": doc, "already_enrolled": False}


@router.get("/quran/surahs")
def list_quran_surahs(db: Database = Depends(get_db)):
    return {"items": quran_service.list_surahs_meta(db)}


@router.get("/quran/surah/{surah_number}")
def get_quran_surah(
    surah_number: int,
    edition: Optional[str] = None,
    db: Database = Depends(get_db),
):
    if surah_number < 1 or surah_number > 114:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="شماره سوره باید بین ۱ تا ۱۱۴ باشد.")
    settings = get_site_settings(db, public_only=True)
    selected_ed = edition or settings.get("features", {}).get("quran_translation", "fa.makarem")
    return quran_service.get_surah_with_translation(db, surah_number, selected_ed)


@router.get("/hadiths")
def list_public_hadiths(db: Database = Depends(get_db)):
    items = _clean_list(list(db.hadiths.find({"is_active": True}).sort("created_at", -1)))
    return {"items": items}


@router.post("/uploads/attachment")
async def upload_public_attachment(
    file: UploadFile = File(...),
    kind: str = Form(default="file"),
):
    """Allow visitors/members to upload image or document attachments for event registration forms."""
    raw = await file.read()
    saved = await save_public_upload_bytes(
        filename=file.filename or "attachment.bin",
        raw_bytes=raw,
        folder="attachments",
        images_only=(kind == "image"),
        max_mb=10,
    )
    return saved


@router.get("/posts")
def list_public_posts(
    category: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = Query(default=20, ge=1, le=100),
    skip: int = Query(default=0, ge=0),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"is_published": True}
    if category:
        query["category"] = category
    if q:
        query["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"summary": {"$regex": q, "$options": "i"}},
        ]
    total = db.posts.count_documents(query)
    items = _clean_list(
        list(
            db.posts.find(query)
            .sort([("is_pinned", -1), ("created_at", -1)])
            .skip(skip)
            .limit(limit)
        )
    )
    return {"items": items, "total": total}


@router.get("/posts/{slug_or_id}")
def get_public_post(slug_or_id: str, db: Database = Depends(get_db)):
    post = db.posts.find_one(
        {"is_published": True, "$or": [{"slug": slug_or_id}, {"id": slug_or_id}]}
    )
    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="مطلب یافت نشد.")
    db.posts.update_one({"id": post["id"]}, {"$inc": {"views_count": 1}})
    post["views_count"] = int(post.get("views_count", 0)) + 1
    post.pop("_id", None)
    return post


@router.get("/events")
def list_public_events(
    category: Optional[str] = None,
    requires_auth: Optional[bool] = None,
    limit: int = Query(default=20, ge=1, le=100),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"status": {"$in": ["published", "closed"]}}
    if category:
        query["category"] = category
    if requires_auth is not None:
        query["requires_auth"] = requires_auth
    items = _clean_list(
        list(db.events.find(query).sort([("is_featured", -1), ("created_at", -1)]).limit(limit))
    )
    return {"items": items}


@router.get("/events/{slug_or_id}")
def get_public_event(slug_or_id: str, db: Database = Depends(get_db)):
    event = db.events.find_one(
        {"status": {"$in": ["published", "closed"]}, "$or": [{"slug": slug_or_id}, {"id": slug_or_id}]}
    )
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    event.pop("_id", None)
    return event


@router.post("/events/{slug_or_id}/register")
def register_event(
    slug_or_id: str,
    req: EventRegistrationRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    return event_service.register_for_event(db, slug_or_id, req, user)


@router.get("/campaigns")
def list_public_campaigns(category: Optional[str] = None, db: Database = Depends(get_db)):
    query: Dict[str, Any] = {"is_active": True}
    if category:
        query["category"] = category
    items = _clean_list(
        list(db.campaigns.find(query).sort([("is_featured", -1), ("created_at", -1)]))
    )
    return {"items": items}


@router.get("/donations/recent")
def recent_public_donations(limit: int = Query(default=10, ge=1, le=30), db: Database = Depends(get_db)):
    payments = list(
        db.payments.find({"purpose": "donation", "status": "paid"})
        .sort("verified_at", -1)
        .limit(limit)
    )
    items = []
    for p in payments:
        items.append(
            {
                "id": p["id"],
                "donor_name": "نیکوکار ناشناس" if p.get("is_anonymous_public") else p.get("full_name", "خیر گرامی"),
                "target_title": p.get("target_title", ""),
                "amount_toman": p.get("amount_toman", 0),
                "verified_at": p.get("verified_at"),
            }
        )
    return {"items": items}


@router.get("/media")
def list_public_media(
    media_type: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = Query(default=30, ge=1, le=100),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"is_public_gallery": True}
    if media_type:
        query["media_type"] = media_type
    if category:
        query["category"] = category
    items = _clean_list(list(db.media_files.find(query).sort("created_at", -1).limit(limit)))
    return {"items": items}


@router.get("/zikr")
def get_zikr_counter(db: Database = Depends(get_db)):
    doc = db.zikr_stats.find_one({"key": "global_salavat"}) or {"count": 0}
    return {"count": int(doc.get("count", 0))}


@router.post("/zikr/increment")
def increment_zikr_counter(amount: int = Query(default=1, ge=1, le=100), db: Database = Depends(get_db)):
    now = utc_now().isoformat()
    db.zikr_stats.update_one(
        {"key": "global_salavat"},
        {"$inc": {"count": amount}, "$set": {"updated_at": now}},
        upsert=True,
    )
    doc = db.zikr_stats.find_one({"key": "global_salavat"})
    return {"count": int(doc.get("count", 0)) if doc else amount}


@router.get("/faqs")
def list_public_faqs(category: Optional[str] = None, db: Database = Depends(get_db)):
    query: Dict[str, Any] = {"is_published": True}
    if category:
        query["category"] = category
    items = _clean_list(list(db.faqs.find(query).sort([("is_featured", -1), ("created_at", -1)])))
    return {"items": items}


@router.post("/faqs/ask")
def ask_public_question(
    req: FaqAskRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=req.guest_name,
        guest_mobile=req.guest_mobile,
        require_auth=False,
        allow_guest=True,
    )
    doc = {
        "id": new_id("faq"),
        "question": req.question.strip(),
        "answer": "",
        "category": req.category.strip() or "احکام و معارف",
        "actor_type": actor_type,
        "user_id": user_id,
        "asked_by": full_name,
        "mobile": mobile,
        "is_published": False,
        "is_featured": False,
        "created_at": utc_now().isoformat(),
    }
    db.faqs.insert_one(doc)
    doc.pop("_id", None)
    return {"faq": doc}


@router.post("/submissions")
def create_submission(
    req: SubmissionCreate,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    site_cfg = get_site_settings(db, public_only=False)
    allow_guest = site_cfg.get("features", {}).get("allow_guest_submissions", True)
    actor_type, user_id, full_name, mobile = resolve_actor(
        user=user,
        guest_name=req.guest_name,
        guest_mobile=req.guest_mobile,
        require_auth=False,
        allow_guest=bool(allow_guest),
    )
    doc = {
        "id": new_id("sub"),
        "tracking_code": f"NDY-MSG-{new_id('')[:6].upper()}",
        "type": req.type,
        "subject": req.subject.strip(),
        "message": req.message.strip(),
        "actor_type": actor_type,
        "user_id": user_id,
        "full_name": full_name,
        "mobile": mobile,
        "status": "new",
        "admin_note": "",
        "created_at": utc_now().isoformat(),
    }
    db.submissions.insert_one(doc)
    doc.pop("_id", None)
    return {"submission": doc}


@router.get("/track/{tracking_code}")
def track_by_code(tracking_code: str, db: Database = Depends(get_db)):
    """Allow guests or users to verify status of their registration or payment by tracking code."""
    code = tracking_code.strip().upper()
    pay = db.payments.find_one({"tracking_code": code})
    if pay:
        pay.pop("_id", None)
        return {
            "kind": "payment",
            "tracking_code": pay["tracking_code"],
            "title": pay["target_title"],
            "amount_toman": pay["amount_toman"],
            "status": pay["status"],
            "payment_method": pay.get("payment_method", "gateway"),
            "ref_id": pay.get("ref_id"),
            "full_name": pay.get("full_name"),
            "actor_type": pay.get("actor_type"),
            "created_at": pay.get("created_at"),
        }
    reg = db.event_registrations.find_one({"tracking_code": code})
    if reg:
        reg.pop("_id", None)
        return {
            "kind": "event_registration",
            "tracking_code": reg["tracking_code"],
            "title": reg["event_title"],
            "status": reg["status"],
            "full_name": reg.get("full_name"),
            "actor_type": reg.get("actor_type"),
            "created_at": reg.get("created_at"),
        }
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="کد پیگیری یافت نشد.")


@router.get("/transparency")
def get_public_transparency(
    purpose: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = Query(default=120, ge=1, le=300),
    db: Database = Depends(get_db),
):
    """Public financial transparency ledger showing paid donations and event payments with privacy masking."""
    all_paid = list(db.payments.find({"status": "paid"}).sort("created_at", -1))
    total_paid_toman = sum(int(p.get("amount_toman", 0) or 0) for p in all_paid)
    donations_total_toman = sum(
        int(p.get("amount_toman", 0) or 0) for p in all_paid if p.get("purpose") == "donation"
    )
    events_total_toman = sum(
        int(p.get("amount_toman", 0) or 0) for p in all_paid if p.get("purpose") == "event"
    )

    filtered = all_paid
    if purpose in ("donation", "event"):
        filtered = [p for p in filtered if p.get("purpose") == purpose]
    if q:
        needle = q.strip().lower()
        filtered = [
            p
            for p in filtered
            if needle in str(p.get("target_title", "")).lower()
            or needle in str(p.get("tracking_code", "")).lower()
            or (not p.get("is_anonymous_public") and needle in str(p.get("full_name", "")).lower())
        ]

    items: List[Dict[str, Any]] = []
    for p in filtered[:limit]:
        items.append(
            {
                "id": p.get("id", ""),
                "tracking_code": p.get("tracking_code", ""),
                "purpose": p.get("purpose", "donation"),
                "target_title": p.get("target_title", ""),
                "amount_toman": int(p.get("amount_toman", 0) or 0),
                "display_name": "خیر گرامی (ناشناس)" if p.get("is_anonymous_public") else (p.get("full_name") or "کاربر مهمان"),
                "masked_mobile": "محرمانه" if p.get("is_anonymous_public") else _mask_mobile(p.get("mobile", "")),
                "method": p.get("payment_method") or p.get("method") or "gateway",
                "is_anonymous_public": bool(p.get("is_anonymous_public", False)),
                "created_at": p.get("created_at", ""),
            }
        )

    return {
        "summary": {
            "total_paid_toman": total_paid_toman,
            "donations_total_toman": donations_total_toman,
            "events_total_toman": events_total_toman,
            "total_transactions_count": len(all_paid),
        },
        "items": items,
    }


@router.get("/devotional")
def list_public_devotional_texts(
    collection: Optional[str] = None,
    q: Optional[str] = None,
    db: Database = Depends(get_db),
):
    """Return devotional texts (Nahj al-Balagha, Sahifa Sajjadiya, Mafatih al-Jinan) managed in admin."""
    query: Dict[str, Any] = {"is_active": True}
    if collection in ("nahj", "sahifa", "mafatih"):
        query["collection"] = collection
    if q:
        query["$or"] = [
            {"title": {"$regex": q.strip(), "$options": "i"}},
            {"category": {"$regex": q.strip(), "$options": "i"}},
            {"text_fa": {"$regex": q.strip(), "$options": "i"}},
        ]
    items = _clean_list(list(db.devotional_texts.find(query).sort([("order", 1), ("created_at", -1)])))
    return {"items": items}
