"""Authentication, OTP (MongoDB TTL-backed), and user/admin management."""

from typing import Any, Dict, Optional
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.permissions import VALID_PERMISSION_KEYS, resolve_admin_permissions
from app.core.security import create_access_token, hash_password, utc_now, verify_password
from app.schemas.auth import (
    AdminCreateRequest,
    AdminUpdateRequest,
)
from app.schemas.common import new_id
from app.services.settings_service import get_site_settings
from app.services.sms_panel import SMSPanel


def _sanitize_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    clean = dict(doc)
    clean.pop("_id", None)
    clean.pop("password_hash", None)
    return clean


def request_otp(db: Database, mobile: str) -> Dict[str, Any]:
    """Send OTP using SMSPanel (constant 1234 until live SMS provider is configured)."""
    site_cfg = get_site_settings(db, public_only=False)
    features = site_cfg.get("features", {})
    if not features.get("enable_otp_login", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ورود با کد یک‌بارمصرف غیرفعال است.",
        )

    return SMSPanel.send_code_to_user(db, mobile, features)


def verify_otp_and_login(
    db: Database, mobile: str, code: str, full_name: Optional[str] = None
) -> Dict[str, Any]:
    SMSPanel.check_code(db, mobile, code)
    now = utc_now()

    user = db.users.find_one({"mobile": mobile})
    if not user:
        site_cfg = get_site_settings(db, public_only=False)
        if not site_cfg.get("features", {}).get("enable_user_registration", True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ثبت‌نام کاربر جدید توسط مدیریت موقتاً غیرفعال شده است.",
            )
        display_name = (full_name or "").strip() or f"کاربر {mobile[-4:]}"
        user = {
            "id": new_id("usr"),
            "full_name": display_name,
            "mobile": mobile,
            "email": None,
            "password_hash": "",
            "role": "member",
            "is_youth_member": False,
            "is_basij_member": False,
            "youth_track": None,
            "basij_unit": None,
            "is_active": True,
            "is_verified": True,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        db.users.insert_one(user)
    else:
        if not user.get("is_active", True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="حساب کاربری شما غیرفعال شده است.",
            )
        clean_name = (full_name or "").strip()
        if clean_name and str(user.get("full_name", "")).startswith("کاربر "):
            db.users.update_one(
                {"id": user["id"]},
                {"$set": {"full_name": clean_name, "updated_at": now.isoformat()}},
            )
            user["full_name"] = clean_name

    token = create_access_token(subject=user["id"], actor_type="user", role=user.get("role", "member"))
    return {"access_token": token, "token_type": "bearer", "user": _sanitize_doc(user)}


def authenticate_admin(db: Database, username: str, password: str) -> Dict[str, Any]:
    admin = db.admins.find_one({"username": username.strip()})
    if not admin or not verify_password(password, admin.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="نام کاربری یا رمز عبور مدیر اشتباه است.",
        )
    if not admin.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="این حساب مدیریتی غیرفعال شده است.",
        )
    db.admins.update_one({"id": admin["id"]}, {"$set": {"last_login_at": utc_now().isoformat()}})
    token = create_access_token(subject=admin["id"], actor_type="admin", role=admin["role"])
    clean_admin = _sanitize_doc(admin)
    clean_admin["permissions"] = resolve_admin_permissions(admin)
    return {"access_token": token, "token_type": "bearer", "admin": clean_admin}


def create_admin_account(db: Database, req: AdminCreateRequest) -> Dict[str, Any]:
    if db.admins.find_one({"username": req.username.strip()}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="این نام کاربری قبلاً ثبت شده است.",
        )
    now = utc_now().isoformat()
    custom_perms = None
    if req.custom_permissions is not None and req.role != "superadmin":
        custom_perms = [p for p in req.custom_permissions if p in VALID_PERMISSION_KEYS]

    doc = {
        "id": new_id("adm"),
        "username": req.username.strip(),
        "full_name": req.full_name.strip(),
        "role": req.role,
        "custom_permissions": custom_perms,
        "password_hash": hash_password(req.password),
        "is_active": True,
        "created_at": now,
        "last_login_at": None,
    }
    db.admins.insert_one(doc)
    clean = _sanitize_doc(doc)
    clean["permissions"] = resolve_admin_permissions(doc)
    return clean


def update_admin_account(db: Database, admin_id: str, req: AdminUpdateRequest) -> Dict[str, Any]:
    admin = db.admins.find_one({"id": admin_id})
    if not admin:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="مدیر یافت نشد.")

    # Prevent demoting or deactivating the last active superadmin
    if admin.get("role") == "superadmin" and admin.get("is_active", True):
        will_deactivate = req.is_active is False
        will_demote = req.role is not None and req.role != "superadmin"
        if will_deactivate or will_demote:
            other_superadmins = db.admins.count_documents(
                {"role": "superadmin", "is_active": True, "id": {"$ne": admin_id}}
            )
            if other_superadmins == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="حداقل یک مدیر کل فعال باید در سیستم باقی بماند.",
                )

    updates: Dict[str, Any] = {}
    if req.full_name is not None:
        updates["full_name"] = req.full_name.strip()
    if req.role is not None:
        updates["role"] = req.role
        if req.role == "superadmin":
            updates["custom_permissions"] = None
    if req.is_active is not None:
        updates["is_active"] = req.is_active
    if req.password is not None:
        updates["password_hash"] = hash_password(req.password)
    if req.reset_to_role_defaults:
        updates["custom_permissions"] = None
    elif req.custom_permissions is not None and (req.role or admin.get("role")) != "superadmin":
        updates["custom_permissions"] = [p for p in req.custom_permissions if p in VALID_PERMISSION_KEYS]

    if updates:
        db.admins.update_one({"id": admin_id}, {"$set": updates})
    updated = db.admins.find_one({"id": admin_id})
    assert updated is not None
    clean = _sanitize_doc(updated)
    clean["permissions"] = resolve_admin_permissions(updated)
    return clean
