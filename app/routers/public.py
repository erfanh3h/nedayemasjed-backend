"""Public website API routes: settings, posts, events, campaigns, media, and submissions."""

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.database import Database

from app.core.database import get_db
from app.core.security import get_optional_user, utc_now
from app.schemas.common import new_id
from app.schemas.events import EventRegistrationRequest
from app.schemas.submissions import SubmissionCreate
from app.services import event_service, resolve_actor
from app.services.settings_service import get_site_settings

router = APIRouter(prefix="/api/public", tags=["Public Website"])


def _clean_list(docs):
    for d in docs:
        d.pop("_id", None)
    return docs


@router.get("/settings")
def public_settings(db: Database = Depends(get_db)):
    return get_site_settings(db, public_only=True)


@router.get("/home")
def public_home_bundle(db: Database = Depends(get_db)):
    """Single aggregated payload for fast public homepage rendering."""
    settings = get_site_settings(db, public_only=True)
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
    return {
        "settings": settings,
        "posts": posts,
        "events": events,
        "campaigns": campaigns,
        "media": media,
    }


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
def list_public_campaigns(db: Database = Depends(get_db)):
    items = _clean_list(
        list(db.campaigns.find({"is_active": True}).sort([("is_featured", -1), ("created_at", -1)]))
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
