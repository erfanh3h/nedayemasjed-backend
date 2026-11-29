"""Common validation helpers and shared schema types."""

import re
import uuid
from typing import Optional
from pydantic import BaseModel

MOBILE_REGEX = re.compile(r"^09\d{9}$")


def normalize_mobile(value: str) -> str:
    """Normalize Persian/Arabic digits and +98 prefix into 09xxxxxxxxx."""
    if not value:
        raise ValueError("شماره موبایل الزامی است.")
    persian_digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    cleaned = value.translate(persian_digits).strip().replace(" ", "").replace("-", "")
    if cleaned.startswith("+98"):
        cleaned = "0" + cleaned[3:]
    elif cleaned.startswith("98") and len(cleaned) == 12:
        cleaned = "0" + cleaned[2:]
    elif cleaned.startswith("9") and len(cleaned) == 10:
        cleaned = "0" + cleaned
    if not MOBILE_REGEX.match(cleaned):
        raise ValueError("فرمت شماره موبایل معتبر نیست (مثال: 09123456789).")
    return cleaned


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}_{uid}" if prefix else uid


def slugify_text(text: str, fallback_prefix: str = "item") -> str:
    cleaned = re.sub(r"[^\w\u0600-\u06FF\s-]", "", text.strip().lower())
    slug = re.sub(r"[\s_]+", "-", cleaned).strip("-")
    if not slug:
        return f"{fallback_prefix}-{uuid.uuid4().hex[:6]}"
    return slug


class GuestActorMixin(BaseModel):
    """Guest identity fields required when an unauthenticated visitor performs an action."""

    guest_name: Optional[str] = None
    guest_mobile: Optional[str] = None
