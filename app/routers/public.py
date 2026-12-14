"""Public website API routes: settings, highlights, posts, events, campaigns, attachments, media, zikr, and Q&A."""

from datetime import timedelta
import hashlib
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from pymongo.database import Database

from app.core.database import get_db
from app.core.security import get_optional_user, utc_now
from app.schemas.common import new_id
from app.schemas.community import ProgramEnrollRequest
from app.schemas.events import EventRegistrationRequest, PollVoteRequest
from app.schemas.qa import FaqAskRequest
from app.schemas.submissions import SubmissionCreate
from app.services import category_service, event_service, payment_service, quran_service, report_service, resolve_actor, tag_service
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
    """Aggregate admin-pinned special events, posts, campaigns, and custom items for the top header bar."""
    highlights: List[Dict[str, str]] = []
    for evt in db.events.find({"status": "published", "show_in_header": True}).sort("created_at", -1).limit(6):
        highlights.append(
            {
                "id": evt["id"],
                "title": evt["title"],
                "url": f"/events/{evt['slug']}",
                "badge": "رویداد ویژه",
                "kind": "event",
                "start_at": str(evt.get("start_at", "")),
            }
        )
    for item in settings.get("header_highlights", []):
        if item.get("enabled", True):
            highlights.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "url": item["url"],
                    "badge": item.get("badge") or "ویژه",
                    "kind": "custom",
                }
            )
    for post in db.posts.find({"is_published": True, "show_in_header": True}).sort("created_at", -1).limit(4):
        highlights.append(
            {
                "id": post["id"],
                "title": post["title"],
                "url": f"/news/{post['slug']}",
                "badge": "خبر ویژه",
                "kind": "post",
            }
        )
    for camp in db.campaigns.find({"is_active": True, "show_in_header": True}).sort("created_at", -1).limit(3):
        highlights.append(
            {
                "id": camp["id"],
                "title": camp["title"],
                "url": f"/donations?campaign={camp['slug']}",
                "badge": "پویش فوری",
                "kind": "campaign",
            }
        )
    return highlights


@router.get("/categories")
def list_public_categories(
    scope: Optional[str] = Query(default=None),
    db: Database = Depends(get_db),
):
    return category_service.list_all_categories(db, scope=scope)


@router.get("/tags")
def list_public_tags(
    limit: int = Query(default=100, ge=1, le=200),
    db: Database = Depends(get_db),
):
    return {"items": tag_service.collect_all_tags(db, include_unpublished=False, limit=limit)}


@router.get("/tags/{tag}")
def get_public_tag_items(
    tag: str,
    db: Database = Depends(get_db),
):
    return tag_service.find_items_by_tag(db, tag)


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
    events = [
        event_service.enrich_event_status(e, db=db)
        for e in db.events.find({"status": "published"})
        .sort([("is_featured", -1), ("created_at", -1)])
        .limit(8)
    ]
    payment_service.release_expired_gateway_reservations(db)
    campaigns = [
        payment_service.enrich_campaign_capacity(c)
        for c in db.campaigns.find({"is_active": True})
        .sort([("is_featured", -1), ("created_at", -1)])
        .limit(6)
    ]
    media = _clean_list(
        list(
            db.media_files.find({"is_public_gallery": True})
            .sort("created_at", -1)
            .limit(8)
        )
    )
    faqs = _sanitize_public_faqs(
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
    zikr_doc = _ensure_zikr_state(db, settings)
    popular_tags = tag_service.collect_all_tags(db, include_unpublished=False, limit=16)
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
        "popular_tags": popular_tags,
        "zikr_count": int(zikr_doc.get("count", 0)),
        "zikr_goal": int(zikr_doc.get("goal", 124000)),
        "zikr_completed_cycles": int(zikr_doc.get("completed_cycles", 0)),
    }


@router.get("/figures")
def list_public_figures(db: Database = Depends(get_db)):
    items = _clean_list(list(db.mosque_figures.find({"is_active": True}).sort("order", 1)))
    return {"items": items}


@router.get("/youth")
def get_public_youth_hub(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    db: Database = Depends(get_db),
):
    settings = get_site_settings(db, public_only=True)
    query: Dict[str, Any] = {"is_active": True}
    if category:
        query["category"] = category
    tag_cond = tag_service.build_tag_filter(tag) if tag else None
    if tag_cond:
        query.update(tag_cond)
    programs = _clean_list(list(db.youth_programs.find(query).sort("order", 1)))
    linked_slugs = [str(p.get("linked_event_slug") or "").strip() for p in programs if p.get("linked_event_slug")]
    event_or: List[Dict[str, Any]] = [{"category": "youth"}]
    if linked_slugs:
        event_or.append({"slug": {"$in": linked_slugs}})
    event_query: Dict[str, Any] = {"status": "published", "$or": event_or}
    if tag_cond:
        event_query.update(tag_cond)
    youth_events = [
        event_service.enrich_event_status(e, db=db)
        for e in db.events.find(event_query).sort("created_at", -1).limit(12)
    ]
    return {
        "config": {
            "enabled": settings.get("features", {}).get("youth_enabled", True),
            "title": settings.get("features", {}).get("youth_title", "باشگاه فرهنگی و معرفتی نوجوانان"),
            "subtitle": settings.get("features", {}).get("youth_subtitle", ""),
            "age_range": settings.get("features", {}).get("youth_age_range", "۱۲ تا ۱۸ سال"),
        },
        "programs": programs,
        "events": youth_events,
    }


@router.get("/basij")
def get_public_basij_hub(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    db: Database = Depends(get_db),
):
    settings = get_site_settings(db, public_only=True)
    query: Dict[str, Any] = {"is_active": True}
    if category:
        query["category"] = category
    tag_cond = tag_service.build_tag_filter(tag) if tag else None
    if tag_cond:
        query.update(tag_cond)
    programs = _clean_list(list(db.basij_programs.find(query).sort("order", 1)))
    linked_slugs = [str(p.get("linked_event_slug") or "").strip() for p in programs if p.get("linked_event_slug")]
    event_or: List[Dict[str, Any]] = [{"category": "basij"}]
    if linked_slugs:
        event_or.append({"slug": {"$in": linked_slugs}})
    event_query: Dict[str, Any] = {"status": "published", "$or": event_or}
    if tag_cond:
        event_query.update(tag_cond)
    basij_events = [
        event_service.enrich_event_status(e, db=db)
        for e in db.events.find(event_query).sort("created_at", -1).limit(12)
    ]
    return {
        "config": {
            "enabled": settings.get("features", {}).get("basij_enabled", True),
            "title": settings.get("features", {}).get("basij_title", "پایگاه مقاومت بسیج مسجد"),
            "subtitle": settings.get("features", {}).get("basij_subtitle", ""),
        },
        "programs": programs,
        "events": basij_events,
        "campaigns": [],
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
    reciter: Optional[str] = None,
    db: Database = Depends(get_db),
):
    if surah_number < 1 or surah_number > 114:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="شماره سوره باید بین ۱ تا ۱۱۴ باشد.")
    return quran_service.get_surah_with_translation(db, surah_number, "fa.makarem", reciter or "ar.alafasy")


@router.get("/quran/page/{page_number}")
def get_quran_page(
    page_number: int,
    edition: Optional[str] = None,
    reciter: Optional[str] = None,
    db: Database = Depends(get_db),
):
    if page_number < 1 or page_number > 604:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="شماره صفحه باید بین ۱ تا ۶۰۴ باشد.")
    return quran_service.get_page_with_translation(db, page_number, "fa.makarem", reciter or "ar.alafasy")


@router.get("/sahifa/dua/{dua_number}")
def get_sahifa_dua(dua_number: int, db: Database = Depends(get_db)):
    if dua_number < 1 or dua_number > 54:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="شماره دعا باید بین ۱ تا ۵۴ باشد.")
    return quran_service.get_sahifa_dua(db, dua_number)


@router.post("/sahifa/sync")
def sync_sahifa_duas(db: Database = Depends(get_db)):
    return quran_service.sync_sahifa_duas(db)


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
    tag: Optional[str] = None,
    q: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    limit: int = Query(default=20, ge=1, le=100),
    skip: int = Query(default=0, ge=0),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"is_published": True}
    if category:
        query["category"] = category
    if tag:
        tag_cond = tag_service.build_tag_filter(tag)
        if tag_cond:
            query.update(tag_cond)
    if q:
        query["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"summary": {"$regex": q, "$options": "i"}},
            {"tags": {"$regex": q, "$options": "i"}},
        ]
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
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
def get_public_post(slug_or_id: str, request: Request, db: Database = Depends(get_db)):
    post = db.posts.find_one(
        {"is_published": True, "$or": [{"slug": slug_or_id}, {"id": slug_or_id}]}
    )
    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="مطلب یافت نشد.")

    visitor_id = (request.headers.get("x-visitor-id") or "").strip()
    if not visitor_id:
        client_host = request.client.host if request.client else "unknown"
        ua = request.headers.get("user-agent", "")
        visitor_id = hashlib.sha256(f"{client_host}:{ua}".encode("utf-8")).hexdigest()[:24]

    day_key = (utc_now() + timedelta(hours=3, minutes=30)).strftime("%Y-%m-%d")
    already_viewed = db.post_views.find_one(
        {"post_id": post["id"], "visitor_id": visitor_id, "day": day_key}
    )
    if not already_viewed:
        db.post_views.insert_one(
            {
                "post_id": post["id"],
                "visitor_id": visitor_id,
                "day": day_key,
                "created_at": utc_now().isoformat(),
            }
        )
        db.posts.update_one({"id": post["id"]}, {"$inc": {"views_count": 1}})
        post["views_count"] = int(post.get("views_count", 0)) + 1

    post.pop("_id", None)
    return post


@router.get("/events")
def list_public_events(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    event_type: Optional[str] = None,
    requires_auth: Optional[bool] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    limit: int = Query(default=20, ge=1, le=100),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"status": {"$in": ["published", "closed"]}}
    if category:
        query["category"] = category
    if tag:
        tag_cond = tag_service.build_tag_filter(tag)
        if tag_cond:
            query.update(tag_cond)
    if event_type == "registration":
        query["$or"] = [{"event_type": "registration"}, {"event_type": {"$exists": False}}]
    elif event_type:
        query["event_type"] = event_type
    if requires_auth is not None:
        query["requires_auth"] = requires_auth
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    items = [
        event_service.enrich_event_status(e, db=db)
        for e in db.events.find(query).sort([("is_featured", -1), ("created_at", -1)]).limit(limit)
    ]
    return {"items": items}


@router.get("/events/{slug_or_id}")
def get_public_event(
    slug_or_id: str,
    request: Request,
    voter_token: Optional[str] = None,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    event = db.events.find_one(
        {"status": {"$in": ["published", "closed"]}, "$or": [{"slug": slug_or_id}, {"id": slug_or_id}]}
    )
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    ip = request.client.host if request.client else "unknown"
    ua = request.headers.get("user-agent", "")
    guest_fp = event_service.build_guest_fingerprint(ip, ua)
    return event_service.enrich_event_status(
        event,
        db=db,
        user=user,
        voter_token=voter_token,
        guest_fingerprint=guest_fp,
    )


@router.post("/events/{slug_or_id}/register")
def register_event(
    slug_or_id: str,
    req: EventRegistrationRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    return event_service.register_for_event(db, slug_or_id, req, user)


@router.post("/events/{slug_or_id}/vote")
def vote_event_poll(
    slug_or_id: str,
    req: PollVoteRequest,
    request: Request,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    ip = request.client.host if request.client else "unknown"
    ua = request.headers.get("user-agent", "")
    guest_fp = event_service.build_guest_fingerprint(ip, ua)
    return event_service.vote_poll(db, slug_or_id, req, user, guest_fingerprint=guest_fp)


@router.get("/campaigns")
def list_public_campaigns(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    db: Database = Depends(get_db),
):
    payment_service.release_expired_gateway_reservations(db)
    query: Dict[str, Any] = {"is_active": True}
    if category:
        query["category"] = category
    if tag:
        tag_cond = tag_service.build_tag_filter(tag)
        if tag_cond:
            query.update(tag_cond)
    items = [
        payment_service.enrich_campaign_capacity(c)
        for c in db.campaigns.find(query).sort([("is_featured", -1), ("created_at", -1)])
    ]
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
    tag: Optional[str] = None,
    limit: int = Query(default=30, ge=1, le=100),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"is_public_gallery": True}
    if media_type:
        query["media_type"] = media_type
    if category:
        query["category"] = category
    if tag:
        tag_cond = tag_service.build_tag_filter(tag)
        if tag_cond:
            query.update(tag_cond)
    items = _clean_list(list(db.media_files.find(query).sort("created_at", -1).limit(limit)))
    return {"items": items}


def _ensure_zikr_state(db: Database, settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = settings or get_site_settings(db, public_only=True)
    goal = int(cfg.get("features", {}).get("zikr_goal", 124000) or 124000)
    if goal <= 0:
        goal = 124000
    doc = db.zikr_stats.find_one({"key": "global_salavat"})
    if not doc:
        doc = {
            "key": "global_salavat",
            "count": 0,
            "completed_cycles": 0,
            "total_all_time": 0,
            "updated_at": utc_now().isoformat(),
        }
        db.zikr_stats.insert_one(dict(doc))
    count = int(doc.get("count", 0))
    completed_cycles = int(doc.get("completed_cycles", 0))
    total_all_time = int(doc.get("total_all_time", count))
    return {
        "count": count,
        "goal": goal,
        "completed_cycles": completed_cycles,
        "total_all_time": total_all_time,
    }


@router.get("/zikr")
def get_zikr_counter(db: Database = Depends(get_db)):
    return _ensure_zikr_state(db)


@router.post("/zikr/increment")
def increment_zikr_counter(amount: int = Query(default=1, ge=1, le=5000), db: Database = Depends(get_db)):
    now = utc_now().isoformat()
    state = _ensure_zikr_state(db)
    goal = state["goal"]
    new_count = state["count"] + amount
    new_total = state["total_all_time"] + amount
    just_completed = False
    completed_cycles = state["completed_cycles"]

    if new_count >= goal:
        cycles_added = new_count // goal
        completed_cycles += cycles_added
        new_count = new_count % goal
        just_completed = True

    db.zikr_stats.update_one(
        {"key": "global_salavat"},
        {
            "$set": {
                "count": new_count,
                "completed_cycles": completed_cycles,
                "total_all_time": new_total,
                "updated_at": now,
            }
        },
        upsert=True,
    )
    return {
        "count": new_count,
        "goal": goal,
        "completed_cycles": completed_cycles,
        "total_all_time": new_total,
        "just_completed": just_completed,
    }


class KhatmPledgeRequest(BaseModel):
    juz_numbers: List[int] = Field(default_factory=list, max_length=30)
    custom_reading: str = Field(default="", max_length=120)


def _get_khatm_summary(db: Database) -> Dict[str, Any]:
    state = db.khatm_state.find_one({"key": "global_khatm"})
    if not state:
        state = {
            "key": "global_khatm",
            "round_number": 1,
            "completed_rounds": 0,
            "total_pledges_count": 0,
            "juz_counts": {str(i): 0 for i in range(1, 31)},
            "updated_at": utc_now().isoformat(),
        }
        db.khatm_state.insert_one(dict(state))

    juz_counts = {str(i): int((state.get("juz_counts") or {}).get(str(i), 0)) for i in range(1, 31)}
    covered_juzs = [i for i in range(1, 31) if juz_counts[str(i)] > 0]
    recent_rows = list(
        db.khatm_pledges.find({}, {"_id": 0, "id": 1, "round_number": 1, "label": 1, "juz_numbers": 1, "created_at": 1})
        .sort("created_at", -1)
        .limit(20)
    )
    return {
        "round_number": int(state.get("round_number", 1)),
        "completed_rounds": int(state.get("completed_rounds", 0)),
        "total_pledges_count": int(state.get("total_pledges_count", 0)),
        "juz_counts": juz_counts,
        "covered_count": len(covered_juzs),
        "remaining_juzs": [i for i in range(1, 31) if juz_counts[str(i)] == 0],
        "recent_contributions": recent_rows,
    }


@router.get("/khatm")
def get_global_khatm(db: Database = Depends(get_db)):
    return _get_khatm_summary(db)


@router.post("/khatm/pledge")
def pledge_global_khatm(req: KhatmPledgeRequest, db: Database = Depends(get_db)):
    valid_juz = sorted({j for j in req.juz_numbers if 1 <= j <= 30})
    custom = req.custom_reading.strip()
    if not valid_juz and not custom:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="لطفاً حداقل یک جزء یا بخش مورد نظر خود را برای تلاوت انتخاب کنید.",
        )

    summary = _get_khatm_summary(db)
    round_num = summary["round_number"]
    completed_rounds = summary["completed_rounds"]
    total_pledges = summary["total_pledges_count"] + 1
    juz_counts = dict(summary["juz_counts"])

    for j in valid_juz:
        juz_counts[str(j)] = juz_counts.get(str(j), 0) + 1

    parts: List[str] = []
    if valid_juz:
        parts.append("جزء " + "، ".join(str(j) for j in valid_juz))
    if custom:
        parts.append(custom)
    label = " · ".join(parts)

    now = utc_now().isoformat()
    db.khatm_pledges.insert_one(
        {
            "id": new_id("kht"),
            "round_number": round_num,
            "juz_numbers": valid_juz,
            "label": label,
            "created_at": now,
        }
    )

    just_completed_round = all(juz_counts.get(str(i), 0) > 0 for i in range(1, 31))
    if just_completed_round:
        completed_rounds += 1
        round_num += 1
        juz_counts = {str(i): 0 for i in range(1, 31)}

    db.khatm_state.update_one(
        {"key": "global_khatm"},
        {
            "$set": {
                "round_number": round_num,
                "completed_rounds": completed_rounds,
                "total_pledges_count": total_pledges,
                "juz_counts": juz_counts,
                "updated_at": now,
            }
        },
        upsert=True,
    )
    out = _get_khatm_summary(db)
    out["just_completed_round"] = just_completed_round
    return out


def _sanitize_public_faq(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Strip private user fields (mobile, user_id) and hide asked_by unless explicitly shared."""
    cleaned = dict(doc)
    cleaned.pop("_id", None)
    cleaned.pop("mobile", None)
    cleaned.pop("user_id", None)
    show_name = bool(cleaned.get("show_asker_name"))
    asked_by = (cleaned.get("asked_by") or "").strip()
    cleaned["show_asker_name"] = show_name
    cleaned["asked_by"] = asked_by if (show_name and asked_by and asked_by != "ناشناس") else None
    return cleaned


def _sanitize_public_faqs(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [_sanitize_public_faq(item) for item in items]


@router.get("/faqs")
def list_public_faqs(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {"is_published": True}
    if category:
        query["category"] = category
    if tag:
        tag_cond = tag_service.build_tag_filter(tag)
        if tag_cond:
            query.update(tag_cond)
    items = _sanitize_public_faqs(list(db.faqs.find(query).sort([("is_featured", -1), ("created_at", -1)])))
    return {"items": items}


@router.post("/faqs/ask")
def ask_public_question(
    req: FaqAskRequest,
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Database = Depends(get_db),
):
    if user:
        actor_type = "user"
        user_id = user["id"]
        full_name = user["full_name"]
        mobile = user["mobile"]
    else:
        actor_type = "guest"
        user_id = None
        full_name = (req.guest_name or "").strip() or "ناشناس"
        mobile = req.guest_mobile or ""

    doc = {
        "id": new_id("faq"),
        "question": req.question.strip(),
        "answer": "",
        "category": req.category.strip() or "احکام و معارف",
        "tags": [],
        "actor_type": actor_type,
        "user_id": user_id,
        "asked_by": full_name,
        "mobile": mobile,
        "show_asker_name": bool(req.show_asker_name),
        "is_published": False,
        "is_featured": False,
        "created_at": utc_now().isoformat(),
    }
    db.faqs.insert_one(doc)
    return {"faq": _sanitize_public_faq(doc)}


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
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    db: Database = Depends(get_db),
):
    """Public aggregated financial transparency summary and charts (no individual payer details)."""
    return report_service.build_public_transparency_report(
        db,
        purpose=purpose,
        from_date=from_date,
        to_date=to_date,
    )


@router.get("/devotional")
def list_public_devotional_texts(
    collection: Optional[str] = None,
    q: Optional[str] = None,
    tag: Optional[str] = None,
    db: Database = Depends(get_db),
):
    """Return devotional texts (Nahj al-Balagha, Sahifa Sajjadiya, Mafatih al-Jinan) managed in admin."""
    query: Dict[str, Any] = {"is_active": True}
    if collection in ("nahj", "sahifa", "mafatih"):
        query["collection"] = collection
    if tag:
        tag_cond = tag_service.build_tag_filter(tag)
        if tag_cond:
            query.update(tag_cond)
    if q:
        query["$or"] = [
            {"title": {"$regex": q.strip(), "$options": "i"}},
            {"category": {"$regex": q.strip(), "$options": "i"}},
            {"text_fa": {"$regex": q.strip(), "$options": "i"}},
        ]
    items = _clean_list(list(db.devotional_texts.find(query).sort([("order", 1), ("created_at", -1)])))
    return {"items": items}
