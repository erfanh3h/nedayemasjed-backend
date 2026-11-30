"""Public user authentication, OTP, profile, and personal activity history routes."""

from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from app.core.database import get_db
from app.core.security import get_current_user, utc_now
from app.schemas.auth import (
    OtpRequestSchema,
    OtpVerifySchema,
    UserProfileUpdate,
)
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["Public Auth"])


def _strip_mongo_ids(docs):
    for d in docs:
        d.pop("_id", None)
    return docs


@router.post("/otp/request")
def request_otp(req: OtpRequestSchema, db: Database = Depends(get_db)):
    return auth_service.request_otp(db, req.mobile)


@router.post("/otp/verify")
def verify_otp(req: OtpVerifySchema, db: Database = Depends(get_db)):
    return auth_service.verify_otp_and_login(db, req.mobile, req.code, req.full_name)


@router.get("/me")
def get_me(user: Dict[str, Any] = Depends(get_current_user)):
    return {"user": user}


@router.put("/me")
def update_me(
    req: UserProfileUpdate,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    updates: Dict[str, Any] = {"updated_at": utc_now().isoformat()}
    if req.full_name is not None:
        updates["full_name"] = req.full_name.strip()
    if req.email is not None:
        updates["email"] = req.email.strip() or None
    if req.is_youth_member is not None:
        updates["is_youth_member"] = req.is_youth_member
    if req.is_basij_member is not None:
        updates["is_basij_member"] = req.is_basij_member
    if req.youth_track is not None:
        updates["youth_track"] = req.youth_track.strip() or None
    if req.basij_unit is not None:
        updates["basij_unit"] = req.basij_unit.strip() or None
    if req.youth_form_answers is not None:
        updates["youth_form_answers"] = req.youth_form_answers
    if req.basij_form_answers is not None:
        updates["basij_form_answers"] = req.basij_form_answers
    db.users.update_one({"id": user["id"]}, {"$set": updates})
    fresh = db.users.find_one({"id": user["id"]})
    assert fresh is not None
    fresh.pop("_id", None)
    fresh.pop("password_hash", None)
    return {"user": fresh}


@router.get("/me/enrollments")
def my_program_enrollments(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    items = list(
        db.program_enrollments.find(
            {"$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}]}
        ).sort("created_at", -1)
    )
    return {"items": _strip_mongo_ids(items)}


@router.get("/me/registrations")
def my_registrations(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    items = list(
        db.event_registrations.find(
            {"$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}]}
        ).sort("created_at", -1)
    )
    return {"items": _strip_mongo_ids(items)}


@router.get("/me/payments")
def my_payments(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    items = list(
        db.payments.find(
            {"$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}]}
        ).sort("created_at", -1)
    )
    return {"items": _strip_mongo_ids(items)}


@router.get("/me/submissions")
def my_submissions(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    items = list(
        db.submissions.find(
            {"$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}]}
        ).sort("created_at", -1)
    )
    return {"items": _strip_mongo_ids(items)}


@router.get("/me/faqs")
def my_faqs(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    items = list(
        db.faqs.find(
            {"$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}]}
        ).sort("created_at", -1)
    )
    return {"items": _strip_mongo_ids(items)}


@router.get("/me/messages")
def my_received_messages(
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    """Return messages received by the logged-in user (direct admin messages and replies)."""
    ownership = {"$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}]}
    raw_items = list(
        db.submissions.find(
            {
                "$and": [
                    ownership,
                    {
                        "$or": [
                            {"type": "admin_message"},
                            {"admin_note": {"$exists": True, "$ne": ""}},
                        ]
                    },
                ]
            }
        ).sort("created_at", -1)
    )
    items = _strip_mongo_ids(raw_items)
    unread_count = sum(1 for item in items if not item.get("is_read", False))
    return {"items": items, "unread_count": unread_count}


@router.post("/me/messages/{message_id}/read")
def mark_my_message_read(
    message_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    """Mark a received message belonging to the logged-in user as read."""
    query = {
        "id": message_id,
        "$or": [{"user_id": user["id"]}, {"mobile": user["mobile"]}],
    }
    doc = db.submissions.find_one(query)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="پیام مورد نظر یافت نشد.")
    db.submissions.update_one(
        {"id": message_id},
        {"$set": {"is_read": True, "read_at": utc_now().isoformat()}},
    )
    return {"ok": True, "id": message_id}
