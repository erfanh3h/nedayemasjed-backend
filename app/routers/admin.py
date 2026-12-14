"""Admin panel API routes: auth, dynamic settings, content, events, media, payments, reports, and granular RBAC."""

import csv
import io
import json
from typing import Any, Dict, List, Literal, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from pymongo.database import Database

from app.core.database import get_db
from app.core.permissions import ALL_PERMISSIONS, ROLE_DEFINITIONS, resolve_admin_permissions
from app.core.security import (
    get_current_admin,
    hash_password,
    require_any_permission,
    require_permission,
    utc_now,
    verify_password,
)
from app.schemas.auth import (
    AdminCreateRequest,
    AdminLoginRequest,
    AdminUpdateRequest,
    ChangePasswordRequest,
    UserAffiliationUpdate,
)
from app.schemas.common import new_id, slugify_text
from app.schemas.community import (
    BasijProgramUpsert,
    DevotionalTextUpsert,
    HadithUpsert,
    MosqueFigureUpsert,
    YouthProgramUpsert,
)
from app.schemas.content import PostCreate, PostUpdate
from app.schemas.events import EventCreate, EventRegistrationStatusUpdate, EventUpdate
from app.schemas.media import MediaUpdateRequest
from app.schemas.payments import (
    CampaignCreate,
    CampaignUpdate,
    CardPaymentEditRequest,
    CardPaymentReviewRequest,
    CashPaymentCreateRequest,
)
from app.schemas.qa import FaqAdminUpsert
from app.schemas.settings import SiteSettingsPatch
from app.schemas.submissions import SubmissionUpdate
from app.services import auth_service, backup_service, category_service, event_service, media_service, payment_service, report_service, tag_service
from app.services.audit_service import record_audit_log
from app.services.settings_service import get_site_settings, update_site_settings

router = APIRouter(prefix="/api/admin", tags=["Admin Panel"])


class CategoryCreateRequest(BaseModel):
    scope: Literal["news", "events", "charity"]
    label: str = Field(..., min_length=1, max_length=100)
    key: Optional[str] = None


def _clean_docs(docs):
    for d in docs:
        d.pop("_id", None)
    return docs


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


# ----------------- Admin Auth & Roles -----------------


@router.post("/auth/login")
def admin_login(req: AdminLoginRequest, db: Database = Depends(get_db)):
    return auth_service.authenticate_admin(db, req.username, req.password)


@router.get("/auth/me")
def admin_me(admin: Dict[str, Any] = Depends(get_current_admin)):
    return {"admin": admin}


@router.get("/roles")
def get_admin_roles(admin: Dict[str, Any] = Depends(get_current_admin)):
    return {
        "roles": list(ROLE_DEFINITIONS.values()),
        "permissions": ALL_PERMISSIONS,
    }


@router.post("/auth/change-password")
def admin_change_password(
    req: ChangePasswordRequest,
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    doc = db.admins.find_one({"id": admin["id"]})
    if not doc or not verify_password(req.current_password, doc.get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="رمز عبور فعلی صحیح نیست.")
    db.admins.update_one({"id": admin["id"]}, {"$set": {"password_hash": hash_password(req.new_password)}})
    record_audit_log(db, admin, "change_password", "admin", admin["id"])
    return {"updated": True}


# ----------------- Dynamic Site Settings -----------------


@router.get("/settings")
def get_admin_settings(
    admin: Dict[str, Any] = Depends(require_permission("settings.manage")),
    db: Database = Depends(get_db),
):
    return get_site_settings(db, public_only=False)


@router.put("/settings")
def put_admin_settings(
    patch: SiteSettingsPatch,
    admin: Dict[str, Any] = Depends(require_permission("settings.manage")),
    db: Database = Depends(get_db),
):
    updated = update_site_settings(db, patch)
    record_audit_log(db, admin, "update_site_settings", "site_settings", "global_site_settings")
    return updated


# ----------------- Posts / News -----------------


@router.get("/posts")
def list_admin_posts(
    q: Optional[str] = None,
    category: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    if category:
        query["category"] = category
    if q:
        query["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"summary": {"$regex": q, "$options": "i"}},
        ]
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    items = _clean_docs(list(db.posts.find(query).sort("created_at", -1)))
    return {"items": items}


@router.post("/posts", status_code=status.HTTP_201_CREATED)
def create_post(
    req: PostCreate,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    now = utc_now().isoformat()
    base_slug = req.slug.strip() if req.slug else slugify_text(req.title, "post")
    slug = _unique_slug(db, "posts", base_slug)
    doc = req.model_dump()
    doc["id"] = new_id("pst")
    doc["slug"] = slug
    doc["views_count"] = 0
    doc["created_at"] = now
    doc["updated_at"] = now
    db.posts.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_post", "post", doc["id"], {"title": doc["title"]})
    return doc


@router.put("/posts/{post_id}")
def update_post(
    post_id: str,
    req: PostUpdate,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    post = db.posts.find_one({"id": post_id})
    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="مطلب یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    if "slug" in updates and updates["slug"]:
        updates["slug"] = _unique_slug(db, "posts", updates["slug"].strip(), exclude_id=post_id)
    updates["updated_at"] = utc_now().isoformat()
    db.posts.update_one({"id": post_id}, {"$set": updates})
    updated = db.posts.find_one({"id": post_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_post", "post", post_id)
    return updated


@router.delete("/posts/{post_id}")
def delete_post(
    post_id: str,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    res = db.posts.delete_one({"id": post_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="مطلب یافت نشد.")
    record_audit_log(db, admin, "delete_post", "post", post_id)
    return {"deleted": True}


# ----------------- Events & Registrations -----------------


@router.get("/events")
def list_admin_events(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(
        require_any_permission("events.manage", "registrations.manage", "youth.manage", "basij.manage")
    ),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    items = [
        event_service.enrich_event_status(e, db=db, include_hidden_results=True)
        for e in _clean_docs(list(db.events.find(query).sort("created_at", -1)))
    ]
    return {"items": items}


@router.post("/events", status_code=status.HTTP_201_CREATED)
def create_event(
    req: EventCreate,
    admin: Dict[str, Any] = Depends(require_permission("events.manage")),
    db: Database = Depends(get_db),
):
    evt = event_service.create_event(db, req)
    record_audit_log(db, admin, "create_event", "event", evt["id"], {"title": evt["title"]})
    return evt


@router.put("/events/{event_id}")
def update_event(
    event_id: str,
    req: EventUpdate,
    admin: Dict[str, Any] = Depends(require_permission("events.manage")),
    db: Database = Depends(get_db),
):
    evt = event_service.update_event(db, event_id, req)
    record_audit_log(db, admin, "update_event", "event", event_id)
    return evt


@router.delete("/events/{event_id}")
def delete_event(
    event_id: str,
    admin: Dict[str, Any] = Depends(require_permission("events.manage")),
    db: Database = Depends(get_db),
):
    res = db.events.delete_one({"id": event_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    db.event_registrations.delete_many({"event_id": event_id})
    db.event_poll_votes.delete_many({"event_id": event_id})
    record_audit_log(db, admin, "delete_event", "event", event_id)
    return {"deleted": True}


@router.get("/events/{event_id}/poll-votes")
def list_event_poll_votes(
    event_id: str,
    admin: Dict[str, Any] = Depends(
        require_any_permission("events.manage", "registrations.manage", "youth.manage", "basij.manage")
    ),
    db: Database = Depends(get_db),
):
    event = db.events.find_one({"id": event_id})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    enriched = event_service.enrich_event_status(event, db=db, include_hidden_results=True)
    items = _clean_docs(list(db.event_poll_votes.find({"event_id": event_id}).sort("created_at", -1)))
    return {"event": enriched, "items": items}


@router.get("/events/{event_id}/poll-votes.csv")
def export_event_poll_votes_csv(
    event_id: str,
    admin: Dict[str, Any] = Depends(
        require_any_permission("events.manage", "registrations.manage", "youth.manage", "basij.manage")
    ),
    db: Database = Depends(get_db),
):
    event = db.events.find_one({"id": event_id})
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رویداد یافت نشد.")
    opt_map = {o["id"]: o["text"] for o in event.get("poll_options", [])}
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["نام", "موبایل", "نوع شرکت‌کننده", "گزینه‌های انتخاب‌شده", "تاریخ"])
    for v in db.event_poll_votes.find({"event_id": event_id}).sort("created_at", -1):
        chosen = "، ".join([opt_map.get(oid, oid) for oid in v.get("option_ids", [])])
        writer.writerow(
            [
                v.get("voter_name", "مهمان"),
                v.get("voter_mobile", ""),
                "عضو" if v.get("actor_type") == "user" else "مهمان",
                chosen,
                v.get("created_at", ""),
            ]
        )
    return Response(
        content=output.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="poll-votes-{event_id}.csv"'},
    )


@router.get("/events/{event_id}/registrations")
def list_event_registrations(
    event_id: str,
    admin: Dict[str, Any] = Depends(require_permission("registrations.manage")),
    db: Database = Depends(get_db),
):
    items = _clean_docs(
        list(db.event_registrations.find({"event_id": event_id}).sort("created_at", -1))
    )
    return {"items": items}


@router.get("/events/{event_id}/registrations.csv")
def export_event_registrations_csv(
    event_id: str,
    admin: Dict[str, Any] = Depends(require_permission("registrations.manage")),
    db: Database = Depends(get_db),
):
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["کد پیگیری", "نام", "موبایل", "نوع کاربر", "وضعیت", "پاسخ‌ها", "تاریخ"])
    for r in db.event_registrations.find({"event_id": event_id}).sort("created_at", -1):
        writer.writerow(
            [
                r.get("tracking_code", ""),
                r.get("full_name", ""),
                r.get("mobile", ""),
                "عضو" if r.get("actor_type") == "user" else "مهمان",
                r.get("status", ""),
                json.dumps(r.get("answers", {}), ensure_ascii=False),
                r.get("created_at", ""),
            ]
        )
    return Response(
        content=output.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="event-{event_id}-registrations.csv"'},
    )


@router.get("/events/{event_id}/registrations.xlsx")
def export_event_registrations_excel(
    event_id: str,
    admin: Dict[str, Any] = Depends(require_permission("registrations.manage")),
    db: Database = Depends(get_db),
):
    xlsx_bytes = report_service.export_event_registrations_xlsx(db, event_id)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="event-{event_id}-registrations.xlsx"'},
    )


@router.patch("/registrations/{reg_id}")
def update_registration_status(
    reg_id: str,
    req: EventRegistrationStatusUpdate,
    admin: Dict[str, Any] = Depends(require_permission("registrations.manage")),
    db: Database = Depends(get_db),
):
    reg = db.event_registrations.find_one({"id": reg_id})
    if not reg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ثبت‌نام یافت نشد.")
    old_active = reg.get("status") in ("confirmed", "checked_in")
    new_active = req.status in ("confirmed", "checked_in")
    db.event_registrations.update_one({"id": reg_id}, {"$set": {"status": req.status}})
    if old_active != new_active:
        delta = 1 if new_active else -1
        db.events.update_one({"id": reg["event_id"]}, {"$inc": {"registered_count": delta}})
    updated = db.event_registrations.find_one({"id": reg_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_registration_status", "registration", reg_id, {"status": req.status})
    return updated


# ----------------- Campaigns & Payments -----------------


@router.get("/campaigns")
def list_admin_campaigns(
    admin: Dict[str, Any] = Depends(require_any_permission("campaigns.manage", "payments.view", "payments.cash")),
    db: Database = Depends(get_db),
):
    payment_service.release_expired_gateway_reservations(db)
    items = [
        payment_service.enrich_campaign_capacity(c)
        for c in db.campaigns.find({}).sort("created_at", -1)
    ]
    return {"items": items}


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
def create_campaign(
    req: CampaignCreate,
    admin: Dict[str, Any] = Depends(require_permission("campaigns.manage")),
    db: Database = Depends(get_db),
):
    now = utc_now().isoformat()
    base_slug = req.slug.strip() if req.slug else slugify_text(req.title, "campaign")
    slug = _unique_slug(db, "campaigns", base_slug)
    doc = req.model_dump()
    if doc.get("is_unlimited") or int(doc.get("goal_amount_toman") or 0) <= 0:
        doc["is_unlimited"] = True
        doc["goal_amount_toman"] = 0
    else:
        doc["is_unlimited"] = False
    doc["id"] = new_id("cmp")
    doc["slug"] = slug
    doc["collected_amount_toman"] = 0
    doc["reserved_amount_toman"] = 0
    doc["created_at"] = now
    doc["updated_at"] = now
    db.campaigns.insert_one(doc)
    record_audit_log(db, admin, "create_campaign", "campaign", doc["id"], {"title": doc["title"], "is_unlimited": doc["is_unlimited"]})
    return payment_service.enrich_campaign_capacity(doc)


@router.put("/campaigns/{campaign_id}")
def update_campaign(
    campaign_id: str,
    req: CampaignUpdate,
    admin: Dict[str, Any] = Depends(require_permission("campaigns.manage")),
    db: Database = Depends(get_db),
):
    camp = db.campaigns.find_one({"id": campaign_id})
    if not camp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="پویش یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    if updates.get("is_unlimited") is True:
        updates["goal_amount_toman"] = 0
    elif "goal_amount_toman" in updates and updates.get("is_unlimited") is None:
        updates["is_unlimited"] = int(updates["goal_amount_toman"] or 0) <= 0
    if "slug" in updates and updates["slug"]:
        updates["slug"] = _unique_slug(db, "campaigns", updates["slug"].strip(), exclude_id=campaign_id)
    updates["updated_at"] = utc_now().isoformat()
    db.campaigns.update_one({"id": campaign_id}, {"$set": updates})
    updated = db.campaigns.find_one({"id": campaign_id})
    assert updated is not None
    record_audit_log(db, admin, "update_campaign", "campaign", campaign_id)
    return payment_service.enrich_campaign_capacity(updated)


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(
    campaign_id: str,
    admin: Dict[str, Any] = Depends(require_permission("campaigns.manage")),
    db: Database = Depends(get_db),
):
    res = db.campaigns.delete_one({"id": campaign_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="پویش یافت نشد.")
    record_audit_log(db, admin, "delete_campaign", "campaign", campaign_id)
    return {"deleted": True}


@router.get("/payments")
def list_admin_payments(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    actor_type: Optional[str] = None,
    q: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("payments.view")),
    db: Database = Depends(get_db),
):
    import re as _re

    query: Dict[str, Any] = {}
    if status_filter:
        query["status"] = status_filter
    if actor_type:
        query["actor_type"] = actor_type
    if q and q.strip():
        escaped = _re.escape(q.strip())
        query["$or"] = [
            {"tracking_code": {"$regex": escaped, "$options": "i"}},
            {"full_name": {"$regex": escaped, "$options": "i"}},
            {"mobile": {"$regex": escaped, "$options": "i"}},
        ]
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    items = _clean_docs(list(db.payments.find(query).sort("created_at", -1).limit(300)))
    return {"items": items}


@router.get("/reports/transparency")
def get_admin_transparency_preview(
    purpose: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("reports.view")),
    db: Database = Depends(get_db),
):
    """Preview the aggregated public financial transparency report from the admin panel."""
    return report_service.build_public_transparency_report(
        db,
        purpose=purpose,
        from_date=from_date,
        to_date=to_date,
    )


@router.patch("/payments/{payment_id}/review")
def review_card_payment(
    payment_id: str,
    req: CardPaymentReviewRequest,
    admin: Dict[str, Any] = Depends(require_any_permission("payments.review", "payments.view")),
    db: Database = Depends(get_db),
):
    updated = payment_service.admin_review_card_payment(db, payment_id, req, admin=admin)
    record_audit_log(db, admin, "review_card_payment", "payment", payment_id, {"decision": req.decision})
    return updated


@router.patch("/payments/{payment_id}/card-edit")
def edit_card_payment(
    payment_id: str,
    req: CardPaymentEditRequest,
    admin: Dict[str, Any] = Depends(require_any_permission("payments.review", "payments.view")),
    db: Database = Depends(get_db),
):
    updated = payment_service.admin_edit_card_payment(db, payment_id, req, admin=admin)
    record_audit_log(
        db,
        admin,
        "edit_card_payment",
        "payment",
        payment_id,
        {
            "amount_toman": updated.get("amount_toman"),
            "status": updated.get("status"),
            "admin_note": updated.get("admin_note", ""),
        },
    )
    return updated


@router.post("/payments/cash", status_code=status.HTTP_201_CREATED)
def record_cash_payment_route(
    req: CashPaymentCreateRequest,
    admin: Dict[str, Any] = Depends(require_any_permission("payments.cash", "payments.view")),
    db: Database = Depends(get_db),
):
    payment = payment_service.record_cash_payment(db, req, admin)
    record_audit_log(
        db,
        admin,
        "record_cash_payment",
        "payment",
        payment["id"],
        {"amount_toman": payment["amount_toman"], "target": payment["target_title"]},
    )
    return payment


# ----------------- Local Media Library -----------------


@router.get("/media")
def list_admin_media(
    media_type: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("media.manage")),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    if media_type:
        query["media_type"] = media_type
    items = _clean_docs(list(db.media_files.find(query).sort("created_at", -1)))
    return {"items": items}


_CONTENT_UPLOAD_PERMS = (
    "media.manage",
    "posts.manage",
    "events.manage",
    "campaigns.manage",
    "settings.manage",
    "submissions.manage",
    "youth.manage",
    "basij.manage",
)


def _assert_upload_permission(admin: Dict[str, Any]) -> None:
    from app.core.permissions import admin_has_permission

    if not any(admin_has_permission(admin, perm) for perm in _CONTENT_UPLOAD_PERMS):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="شما مجوز آپلود فایل را ندارید.")


@router.post("/upload-cover", status_code=status.HTTP_201_CREATED)
async def upload_cover_image(
    file: UploadFile = File(...),
    category: str = Form(default="covers"),
    title: str = Form(default=""),
    is_public_gallery: bool = Form(default=False),
    tags: str = Form(default=""),
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    """Upload a cover/profile image (JPG/PNG/WEBP/GIF/SVG) for news, events, campaigns, figures, or settings."""
    from pathlib import Path as _Path

    _assert_upload_permission(admin)

    ext = _Path(file.filename or "").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".bmp", ".avif"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="تنها فایل‌های تصویری استاندارد (JPG, PNG, WEBP, GIF, SVG) مجاز هستند.",
        )

    doc = await media_service.save_media_file(
        db=db,
        file=file,
        title=title or "تصویر شاخص",
        category=category,
        description="آپلود مستقیم تصویر از فرم پنل مدیریت",
        is_public_gallery=is_public_gallery,
        uploaded_by=admin["username"],
        tags=tag_service.normalize_tags(tags),
    )
    record_audit_log(
        db,
        admin,
        "upload_cover",
        "media",
        doc["id"],
        {"category": category, "url": doc["url"], "is_public_gallery": is_public_gallery},
    )
    return doc


@router.post("/upload-file", status_code=status.HTTP_201_CREATED)
async def upload_admin_form_file(
    file: UploadFile = File(...),
    category: str = Form(default="attachments"),
    title: str = Form(default=""),
    is_public_gallery: bool = Form(default=False),
    tags: str = Form(default=""),
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    """Upload any safe file type directly from admin forms (e.g., news post attachments, docs, voices, videos)."""
    _assert_upload_permission(admin)

    doc = await media_service.save_media_file(
        db=db,
        file=file,
        title=title,
        category=category,
        description="آپلود مستقیم فایل از فرم پنل مدیریت",
        is_public_gallery=is_public_gallery,
        uploaded_by=admin["username"],
        allow_any_file=True,
        tags=tag_service.normalize_tags(tags),
    )
    record_audit_log(
        db,
        admin,
        "upload_file",
        "media",
        doc["id"],
        {"category": category, "filename": doc["original_filename"], "media_type": doc["media_type"]},
    )
    return doc


@router.post("/media/upload", status_code=status.HTTP_201_CREATED)
async def upload_media(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    category: str = Form(default="general"),
    description: str = Form(default=""),
    is_public_gallery: bool = Form(default=True),
    allow_any_file: bool = Form(default=True),
    tags: str = Form(default=""),
    admin: Dict[str, Any] = Depends(require_permission("media.manage")),
    db: Database = Depends(get_db),
):
    doc = await media_service.save_media_file(
        db=db,
        file=file,
        title=title,
        category=category,
        description=description,
        is_public_gallery=is_public_gallery,
        uploaded_by=admin["username"],
        allow_any_file=allow_any_file,
        tags=tag_service.normalize_tags(tags),
    )
    record_audit_log(db, admin, "upload_media", "media", doc["id"], {"filename": doc["original_filename"]})
    return doc


@router.put("/media/{media_id}")
def update_media_meta(
    media_id: str,
    req: MediaUpdateRequest,
    admin: Dict[str, Any] = Depends(require_permission("media.manage")),
    db: Database = Depends(get_db),
):
    if not db.media_files.find_one({"id": media_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="رسانه یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    if updates:
        db.media_files.update_one({"id": media_id}, {"$set": updates})
    updated = db.media_files.find_one({"id": media_id})
    assert updated is not None
    updated.pop("_id", None)
    return updated


@router.delete("/media/{media_id}")
def delete_media(
    media_id: str,
    admin: Dict[str, Any] = Depends(require_permission("media.manage")),
    db: Database = Depends(get_db),
):
    media_service.delete_media_file(db, media_id)
    record_audit_log(db, admin, "delete_media", "media", media_id)
    return {"deleted": True}


# ----------------- Users & Guest Submissions -----------------


@router.get("/users")
def list_users(
    q: Optional[str] = None,
    affiliation: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("users.manage")),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    if affiliation == "youth":
        query["is_youth_member"] = True
    elif affiliation == "basij":
        query["is_basij_member"] = True
    if q:
        query["$or"] = [
            {"full_name": {"$regex": q, "$options": "i"}},
            {"mobile": {"$regex": q, "$options": "i"}},
        ]
    users = list(db.users.find(query).sort("created_at", -1).limit(300))
    for u in users:
        u.pop("_id", None)
        u.pop("password_hash", None)
    return {"items": users}


@router.patch("/users/{user_id}/affiliation")
def update_user_affiliation(
    user_id: str,
    req: UserAffiliationUpdate,
    admin: Dict[str, Any] = Depends(require_permission("users.manage")),
    db: Database = Depends(get_db),
):
    user = db.users.find_one({"id": user_id})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="کاربر یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    updates["updated_at"] = utc_now().isoformat()
    db.users.update_one({"id": user_id}, {"$set": updates})
    updated = db.users.find_one({"id": user_id})
    assert updated is not None
    updated.pop("_id", None)
    updated.pop("password_hash", None)
    record_audit_log(db, admin, "update_user_affiliation", "user", user_id, updates)
    return updated


@router.patch("/users/{user_id}/toggle-active")
def toggle_user_active(
    user_id: str,
    admin: Dict[str, Any] = Depends(require_permission("users.manage")),
    db: Database = Depends(get_db),
):
    user = db.users.find_one({"id": user_id})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="کاربر یافت نشد.")
    new_state = not bool(user.get("is_active", True))
    db.users.update_one({"id": user_id}, {"$set": {"is_active": new_state}})
    record_audit_log(db, admin, "toggle_user_active", "user", user_id, {"is_active": new_state})
    return {"id": user_id, "is_active": new_state}


class AdminUserMessageRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=80)
    subject: str = Field(..., min_length=2, max_length=180)
    message: str = Field(..., min_length=2, max_length=3000)


@router.post("/users/message", status_code=status.HTTP_201_CREATED)
def send_message_to_users(
    req: AdminUserMessageRequest,
    admin: Dict[str, Any] = Depends(require_permission("users.manage")),
    db: Database = Depends(get_db),
):
    """Send a direct message from admin panel to one user (or 'all' active users) visible in their پیام‌ها."""
    if req.user_id == "all":
        targets = list(db.users.find({"is_active": True}))
        if not targets:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="کاربر فعالی برای ارسال پیام یافت نشد.")
    else:
        user = db.users.find_one({"id": req.user_id})
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="کاربر یافت نشد.")
        targets = [user]

    now = utc_now().isoformat()
    created_items: List[Dict[str, Any]] = []
    for target in targets:
        doc = {
            "id": new_id("sub"),
            "tracking_code": f"NDY-MSG-{new_id('')[:6].upper()}",
            "type": "admin_message",
            "sender": "admin",
            "admin_username": admin["username"],
            "actor_type": "user",
            "user_id": target["id"],
            "full_name": target.get("full_name", ""),
            "mobile": target.get("mobile", ""),
            "subject": req.subject.strip(),
            "message": req.message.strip(),
            "status": "resolved",
            "admin_note": "",
            "is_read": False,
            "created_at": now,
        }
        db.submissions.insert_one(doc)
        doc.pop("_id", None)
        created_items.append(doc)

    record_audit_log(
        db,
        admin,
        "send_user_message",
        "user",
        req.user_id,
        {"sent_count": len(created_items), "subject": req.subject.strip()},
    )
    return {"sent_count": len(created_items), "items": created_items}


@router.get("/submissions")
def list_submissions(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    if status_filter:
        query["status"] = status_filter
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    items = _clean_docs(list(db.submissions.find(query).sort("created_at", -1).limit(300)))
    return {"items": items}


@router.patch("/submissions/{submission_id}")
def update_submission(
    submission_id: str,
    req: SubmissionUpdate,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    if not db.submissions.find_one({"id": submission_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="درخواست یافت نشد.")
    updates = req.model_dump(exclude_unset=True)
    if updates:
        db.submissions.update_one({"id": submission_id}, {"$set": updates})
    updated = db.submissions.find_one({"id": submission_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_submission", "submission", submission_id)
    return updated


# ----------------- FAQs / Q&A -----------------


@router.get("/faqs")
def list_admin_faqs(
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    items = _clean_docs(list(db.faqs.find({}).sort("created_at", -1)))
    return {"items": items}


@router.post("/faqs", status_code=status.HTTP_201_CREATED)
def create_admin_faq(
    req: FaqAdminUpsert,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    doc = req.model_dump()
    doc["id"] = new_id("faq")
    doc["actor_type"] = "admin"
    doc["asked_by"] = admin["full_name"]
    doc["created_at"] = utc_now().isoformat()
    db.faqs.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_faq", "faq", doc["id"])
    return doc


@router.put("/faqs/{faq_id}")
def update_admin_faq(
    faq_id: str,
    req: FaqAdminUpsert,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    if not db.faqs.find_one({"id": faq_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="پرسش یافت نشد.")
    db.faqs.update_one({"id": faq_id}, {"$set": req.model_dump()})
    updated = db.faqs.find_one({"id": faq_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_faq", "faq", faq_id)
    return updated


@router.delete("/faqs/{faq_id}")
def delete_admin_faq(
    faq_id: str,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    res = db.faqs.delete_one({"id": faq_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="پرسش یافت نشد.")
    record_audit_log(db, admin, "delete_faq", "faq", faq_id)
    return {"deleted": True}


# ----------------- Mosque Figures (چهره‌های شاخص مسجد) -----------------


@router.get("/figures")
def list_admin_figures(
    admin: Dict[str, Any] = Depends(require_any_permission("figures.manage", "submissions.manage")),
    db: Database = Depends(get_db),
):
    items = _clean_docs(list(db.mosque_figures.find({}).sort("order", 1)))
    return {"items": items}


@router.post("/figures", status_code=status.HTTP_201_CREATED)
def create_admin_figure(
    req: MosqueFigureUpsert,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    doc = req.model_dump()
    doc["id"] = new_id("fig")
    doc["created_at"] = utc_now().isoformat()
    db.mosque_figures.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_figure", "figure", doc["id"], {"name": doc["full_name"]})
    return doc


@router.put("/figures/{figure_id}")
def update_admin_figure(
    figure_id: str,
    req: MosqueFigureUpsert,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    if not db.mosque_figures.find_one({"id": figure_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="شخصیت یافت نشد.")
    db.mosque_figures.update_one({"id": figure_id}, {"$set": req.model_dump()})
    updated = db.mosque_figures.find_one({"id": figure_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_figure", "figure", figure_id)
    return updated


@router.delete("/figures/{figure_id}")
def delete_admin_figure(
    figure_id: str,
    admin: Dict[str, Any] = Depends(require_permission("submissions.manage")),
    db: Database = Depends(get_db),
):
    res = db.mosque_figures.delete_one({"id": figure_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="شخصیت یافت نشد.")
    record_audit_log(db, admin, "delete_figure", "figure", figure_id)
    return {"deleted": True}


# ----------------- Youth Hub Programs (نوجوانان) -----------------


@router.get("/youth")
def list_admin_youth_programs(
    admin: Dict[str, Any] = Depends(require_permission("youth.manage")),
    db: Database = Depends(get_db),
):
    items = _clean_docs(list(db.youth_programs.find({}).sort("order", 1)))
    return {"items": items}


@router.post("/youth", status_code=status.HTTP_201_CREATED)
def create_admin_youth_program(
    req: YouthProgramUpsert,
    admin: Dict[str, Any] = Depends(require_permission("youth.manage")),
    db: Database = Depends(get_db),
):
    doc = req.model_dump()
    doc["id"] = new_id("yth")
    doc["created_at"] = utc_now().isoformat()
    db.youth_programs.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_youth_program", "youth", doc["id"], {"title": doc["title"]})
    return doc


@router.put("/youth/{program_id}")
def update_admin_youth_program(
    program_id: str,
    req: YouthProgramUpsert,
    admin: Dict[str, Any] = Depends(require_permission("youth.manage")),
    db: Database = Depends(get_db),
):
    if not db.youth_programs.find_one({"id": program_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="برنامه نوجوانان یافت نشد.")
    db.youth_programs.update_one({"id": program_id}, {"$set": req.model_dump()})
    updated = db.youth_programs.find_one({"id": program_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_youth_program", "youth", program_id)
    return updated


@router.delete("/youth/{program_id}")
def delete_admin_youth_program(
    program_id: str,
    admin: Dict[str, Any] = Depends(require_permission("youth.manage")),
    db: Database = Depends(get_db),
):
    res = db.youth_programs.delete_one({"id": program_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="برنامه نوجوانان یافت نشد.")
    record_audit_log(db, admin, "delete_youth_program", "youth", program_id)
    return {"deleted": True}


# ----------------- Basij Hub Programs (پایگاه بسیج مسجد) -----------------


@router.get("/basij")
def list_admin_basij_programs(
    admin: Dict[str, Any] = Depends(require_permission("basij.manage")),
    db: Database = Depends(get_db),
):
    items = _clean_docs(list(db.basij_programs.find({}).sort("order", 1)))
    return {"items": items}


@router.post("/basij", status_code=status.HTTP_201_CREATED)
def create_admin_basij_program(
    req: BasijProgramUpsert,
    admin: Dict[str, Any] = Depends(require_permission("basij.manage")),
    db: Database = Depends(get_db),
):
    doc = req.model_dump()
    doc["id"] = new_id("bsj")
    doc["created_at"] = utc_now().isoformat()
    db.basij_programs.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_basij_program", "basij", doc["id"], {"title": doc["title"]})
    return doc


@router.put("/basij/{program_id}")
def update_admin_basij_program(
    program_id: str,
    req: BasijProgramUpsert,
    admin: Dict[str, Any] = Depends(require_permission("basij.manage")),
    db: Database = Depends(get_db),
):
    if not db.basij_programs.find_one({"id": program_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="برنامه بسیج یافت نشد.")
    db.basij_programs.update_one({"id": program_id}, {"$set": req.model_dump()})
    updated = db.basij_programs.find_one({"id": program_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_basij_program", "basij", program_id)
    return updated


@router.delete("/basij/{program_id}")
def delete_admin_basij_program(
    program_id: str,
    admin: Dict[str, Any] = Depends(require_permission("basij.manage")),
    db: Database = Depends(get_db),
):
    res = db.basij_programs.delete_one({"id": program_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="برنامه بسیج یافت نشد.")
    record_audit_log(db, admin, "delete_basij_program", "basij", program_id)
    return {"deleted": True}


def _assert_program_enrollment_permission(admin: Dict[str, Any], kind: Optional[str]) -> Optional[str]:
    """Allow superadmin, registrations.manage, youth.manage, and basij.manage to view/export permitted enrollments."""
    perms = set(admin.get("permissions", []))
    is_global = "*" in perms or "registrations.manage" in perms or ("youth.manage" in perms and "basij.manage" in perms)
    if is_global:
        return kind
    if kind == "youth":
        if "youth.manage" not in perms:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="دسترسی به اعلام آمادگی نوجوانان ندارید.")
        return "youth"
    if kind == "basij":
        if "basij.manage" not in perms:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="دسترسی به اعلام آمادگی بسیج ندارید.")
        return "basij"
    if "youth.manage" in perms:
        return "youth"
    if "basij.manage" in perms:
        return "basij"
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="دسترسی کافی ندارید.")


@router.get("/programs/enrollments")
def list_program_enrollments(
    kind: Optional[str] = None,
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    scoped_kind = _assert_program_enrollment_permission(admin, kind)
    query: Dict[str, Any] = {}
    if scoped_kind:
        query["kind"] = scoped_kind
    items = _clean_docs(list(db.program_enrollments.find(query).sort("created_at", -1).limit(300)))
    return {"items": items}


@router.get("/programs/enrollments.xlsx")
def export_program_enrollments_excel(
    kind: Optional[str] = None,
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    scoped_kind = _assert_program_enrollment_permission(admin, kind)
    xlsx_bytes = report_service.export_program_enrollments_xlsx(db, scoped_kind or "")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="program-enrollments.xlsx"'},
    )


# ----------------- Daily Hadiths (کلام نور / حدیث روز) -----------------


@router.get("/hadiths")
def list_admin_hadiths(
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    items = _clean_docs(list(db.hadiths.find({}).sort([("is_pinned_today", -1), ("created_at", -1)])))
    return {"items": items}


@router.post("/hadiths", status_code=status.HTTP_201_CREATED)
def create_admin_hadith(
    req: HadithUpsert,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    doc = req.model_dump()
    doc["id"] = new_id("had")
    doc["created_at"] = utc_now().isoformat()
    if doc.get("is_pinned_today"):
        db.hadiths.update_many({}, {"$set": {"is_pinned_today": False}})
    db.hadiths.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_hadith", "hadith", doc["id"])
    return doc


@router.post("/hadiths/{hadith_id}/pin-today")
def pin_hadith_today(
    hadith_id: str,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    target = db.hadiths.find_one({"id": hadith_id})
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="حدیث یافت نشد.")
    will_pin = not bool(target.get("is_pinned_today", False))
    db.hadiths.update_many({}, {"$set": {"is_pinned_today": False}})
    if will_pin:
        db.hadiths.update_one({"id": hadith_id}, {"$set": {"is_pinned_today": True, "is_active": True}})
    updated = db.hadiths.find_one({"id": hadith_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "pin_hadith_today", "hadith", hadith_id, {"pinned": will_pin})
    return updated


@router.delete("/hadiths/{hadith_id}")
def delete_admin_hadith(
    hadith_id: str,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    res = db.hadiths.delete_one({"id": hadith_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="حدیث یافت نشد.")
    record_audit_log(db, admin, "delete_hadith", "hadith", hadith_id)
    return {"deleted": True}


# ----------------- Devotional Texts (نهج‌البلاغه، صحیفه سجادیه، مفاتیح) -----------------


@router.get("/devotional")
def list_admin_devotional_texts(
    collection: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    if collection in ("nahj", "sahifa", "mafatih"):
        query["collection"] = collection
    items = _clean_docs(list(db.devotional_texts.find(query).sort([("collection", 1), ("order", 1), ("created_at", -1)])))
    return {"items": items}


@router.post("/devotional", status_code=status.HTTP_201_CREATED)
def create_admin_devotional_text(
    req: DevotionalTextUpsert,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    doc = req.model_dump()
    doc["id"] = new_id("dev")
    doc["created_at"] = utc_now().isoformat()
    db.devotional_texts.insert_one(doc)
    doc.pop("_id", None)
    record_audit_log(db, admin, "create_devotional", "devotional", doc["id"])
    return doc


@router.put("/devotional/{item_id}")
def update_admin_devotional_text(
    item_id: str,
    req: DevotionalTextUpsert,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    if not db.devotional_texts.find_one({"id": item_id}):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="محتوای معنوی یافت نشد.")
    db.devotional_texts.update_one({"id": item_id}, {"$set": req.model_dump()})
    updated = db.devotional_texts.find_one({"id": item_id})
    assert updated is not None
    updated.pop("_id", None)
    record_audit_log(db, admin, "update_devotional", "devotional", item_id)
    return updated


@router.delete("/devotional/{item_id}")
def delete_admin_devotional_text(
    item_id: str,
    admin: Dict[str, Any] = Depends(require_permission("posts.manage")),
    db: Database = Depends(get_db),
):
    res = db.devotional_texts.delete_one({"id": item_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="محتوای معنوی یافت نشد.")
    record_audit_log(db, admin, "delete_devotional", "devotional", item_id)
    return {"deleted": True}


# ----------------- Reports & Exports -----------------


@router.get("/reports/overview")
def get_reports_overview(
    admin: Dict[str, Any] = Depends(require_permission("dashboard.view")),
    db: Database = Depends(get_db),
):
    data = report_service.build_overview_report(db)
    perms = admin.get("permissions", [])
    if "*" not in perms and "reports.view" not in perms:
        # Non-financial roles only see non-monetary operational KPIs
        data["kpis"]["total_revenue_toman"] = 0
        data["kpis"]["total_donations_toman"] = 0
        data["kpis"]["total_event_revenue_toman"] = 0
        data["daily_revenue"] = []
        data["campaigns"] = []
    return data


@router.get("/reports/payments.csv")
def download_payments_csv(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("reports.export")),
    db: Database = Depends(get_db),
):
    csv_text = report_service.export_payments_csv(db, from_date=from_date, to_date=to_date)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nedayemasjed-payments.csv"'},
    )


@router.get("/reports/payments.xlsx")
def download_payments_xlsx(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_permission("reports.export")),
    db: Database = Depends(get_db),
):
    xlsx_bytes = report_service.export_payments_xlsx(db, from_date=from_date, to_date=to_date)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="nedayemasjed-payments.xlsx"'},
    )


# ----------------- Admin Accounts, Audit Logs & Backup -----------------


@router.get("/admins")
def list_admins(
    admin: Dict[str, Any] = Depends(require_permission("admins.manage")),
    db: Database = Depends(get_db),
):
    items = list(db.admins.find({}).sort("created_at", -1))
    for a in items:
        a.pop("_id", None)
        a.pop("password_hash", None)
        a["permissions"] = resolve_admin_permissions(a)
    return {"items": items}


@router.post("/admins", status_code=status.HTTP_201_CREATED)
def create_admin(
    req: AdminCreateRequest,
    admin: Dict[str, Any] = Depends(require_permission("admins.manage")),
    db: Database = Depends(get_db),
):
    created = auth_service.create_admin_account(db, req)
    record_audit_log(
        db,
        admin,
        "create_admin",
        "admin",
        created["id"],
        {"username": created["username"], "role": created["role"]},
    )
    return created


@router.put("/admins/{target_admin_id}")
def update_admin(
    target_admin_id: str,
    req: AdminUpdateRequest,
    admin: Dict[str, Any] = Depends(require_permission("admins.manage")),
    db: Database = Depends(get_db),
):
    if target_admin_id == admin["id"]:
        if req.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="امکان غیرفعال کردن حساب خودتان وجود ندارد.",
            )
        if req.role is not None and req.role != admin["role"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="امکان تغییر نقش حساب فعلی خودتان وجود ندارد.",
            )
        if req.custom_permissions is not None and admin.get("role") != "superadmin" and "admins.manage" not in req.custom_permissions:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="امکان حذف مجوز مدیریت مدیران از حساب فعلی خودتان وجود ندارد.",
            )
    updated = auth_service.update_admin_account(db, target_admin_id, req)
    record_audit_log(db, admin, "update_admin", "admin", target_admin_id)
    return updated


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    admin: Dict[str, Any] = Depends(require_any_permission("audit.view", "system.backup")),
    db: Database = Depends(get_db),
):
    query: Dict[str, Any] = {}
    date_cond = report_service.build_created_at_range_filter(from_date, to_date)
    if date_cond:
        query["created_at"] = date_cond
    items = _clean_docs(list(db.audit_logs.find(query).sort("created_at", -1).limit(limit)))
    return {"items": items}


@router.get("/system/backup")
def export_json_backup(
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
    db: Database = Depends(get_db),
):
    payload = backup_service.build_backup_payload(db, created_by=admin["username"])
    record_audit_log(db, admin, "export_backup", "system", "backup")
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="nedayemasjed-backup.json"'},
    )


@router.get("/system/backup.zip")
def export_zip_backup(
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
    db: Database = Depends(get_db),
):
    zip_bytes, _ = backup_service.build_zip_backup_bytes(db, created_by=admin["username"])
    record_audit_log(db, admin, "export_zip_backup", "system", "backup.zip")
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="nedayemasjed-full-backup.zip"'},
    )


@router.get("/system/backups")
def list_system_backups(
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
):
    return {"items": backup_service.list_server_backups()}


@router.post("/system/backups", status_code=status.HTTP_201_CREATED)
def create_system_backup(
    include_media: bool = Query(default=False),
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
    db: Database = Depends(get_db),
):
    created = backup_service.create_server_backup(
        db,
        created_by=admin["username"],
        include_media=include_media,
    )
    record_audit_log(
        db,
        admin,
        "create_backup_snapshot",
        "system",
        created["filename"],
        {"format": created["format"], "total_records": created["total_records"]},
    )
    return created


@router.get("/system/backups/{filename}/download")
def download_saved_backup(
    filename: str,
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
):
    path = backup_service.resolve_backup_file(filename)
    media_type = "application/zip" if path.suffix.lower() == ".zip" else "application/json"
    return Response(
        content=path.read_bytes(),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
    )


@router.post("/system/backups/{filename}/restore")
def restore_saved_backup(
    filename: str,
    mode: str = Query(default="replace"),
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
    db: Database = Depends(get_db),
):
    restore_mode = "merge" if mode == "merge" else "replace"
    path = backup_service.resolve_backup_file(filename)
    result = backup_service.restore_backup_bytes(db, path.read_bytes(), path.name, mode=restore_mode)
    record_audit_log(db, admin, "restore_backup_snapshot", "system", filename, result)
    return result


@router.post("/system/backups/restore")
async def upload_and_restore_backup(
    file: UploadFile = File(...),
    mode: str = Form(default="replace"),
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
    db: Database = Depends(get_db),
):
    restore_mode = "merge" if mode == "merge" else "replace"
    raw = await file.read()
    result = backup_service.restore_backup_bytes(
        db,
        raw,
        file.filename or "backup.json",
        mode=restore_mode,
    )
    record_audit_log(db, admin, "restore_uploaded_backup", "system", file.filename or "upload", result)
    return result


@router.delete("/system/backups/{filename}")
def delete_saved_backup(
    filename: str,
    admin: Dict[str, Any] = Depends(require_permission("system.backup")),
    db: Database = Depends(get_db),
):
    backup_service.delete_server_backup(filename)
    record_audit_log(db, admin, "delete_backup_snapshot", "system", filename)
    return {"deleted": True}


# ----------------- Dynamic Categories (News, Events, Charity) -----------------


@router.get("/categories")
def list_admin_categories(
    scope: Optional[str] = Query(default=None),
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    return category_service.list_all_categories(db, scope=scope)


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_admin_category(
    req: CategoryCreateRequest,
    admin: Dict[str, Any] = Depends(
        require_any_permission(
            "categories.manage",
            "posts.manage",
            "events.manage",
            "campaigns.manage",
            "settings.manage",
        )
    ),
    db: Database = Depends(get_db),
):
    scope_perm = {"news": "posts.manage", "events": "events.manage", "charity": "campaigns.manage"}[req.scope]
    perms = admin.get("permissions") or []
    if "*" not in perms and "categories.manage" not in perms and "settings.manage" not in perms and scope_perm not in perms:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="شما دسترسی ایجاد دسته‌بندی برای این بخش را ندارید.",
        )
    created = category_service.create_category(db, scope=req.scope, label=req.label, key=req.key)
    record_audit_log(db, admin, "create_category", "category", created["id"], {"scope": req.scope, "label": req.label})
    return created


@router.delete("/categories/{category_id}")
def delete_admin_category(
    category_id: str,
    admin: Dict[str, Any] = Depends(
        require_any_permission(
            "categories.manage",
            "posts.manage",
            "events.manage",
            "campaigns.manage",
            "settings.manage",
        )
    ),
    db: Database = Depends(get_db),
):
    res = category_service.delete_category(db, category_id)
    record_audit_log(db, admin, "delete_category", "category", category_id)
    return res


# ----------------- Hashtags Directory (Admin Suggestions) -----------------


@router.get("/tags")
def list_admin_tags(
    admin: Dict[str, Any] = Depends(get_current_admin),
    db: Database = Depends(get_db),
):
    return {"items": tag_service.collect_all_tags(db, include_unpublished=True, limit=150)}
