"""Business logic services and shared actor-resolution helpers."""

from typing import Any, Dict, Optional, Tuple
from fastapi import HTTPException, status

from app.schemas.common import normalize_mobile


def resolve_actor(
    user: Optional[Dict[str, Any]],
    guest_name: Optional[str],
    guest_mobile: Optional[str],
    require_auth: bool = False,
    allow_guest: bool = True,
) -> Tuple[str, Optional[str], str, str]:
    """
    Resolve an action's actor uniformly for logged-in users and guests.

    Returns (actor_type, user_id, full_name, mobile).
    """
    if user:
        return "user", user["id"], user["full_name"], user["mobile"]

    if require_auth:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="این بخش فقط برای کاربران عضو (وارد شده) فعال است. لطفاً ابتدا وارد حساب خود شوید.",
        )

    if not allow_guest:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="امکان ثبت مهمان در حال حاضر غیرفعال است. لطفاً وارد حساب خود شوید.",
        )

    name = (guest_name or "").strip()
    if len(name) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="برای ثبت به عنوان مهمان، وارد کردن نام و نام خانوادگی الزامی است.",
        )
    if not guest_mobile:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="برای ثبت به عنوان مهمان، وارد کردن شماره موبایل معتبر الزامی است.",
        )
    mobile = normalize_mobile(guest_mobile)
    return "guest", None, name, mobile
