"""Granular RBAC roles and permissions for Nedayemasjed admin panel."""

from typing import Any, Dict, List

ALL_PERMISSIONS: List[Dict[str, str]] = [
    {"key": "dashboard.view", "label": "مشاهده داشبورد و آمار کلی", "group": "گزارش"},
    {"key": "settings.manage", "label": "تغییر تنظیمات، ظاهر، منوها و درگاه", "group": "سیستم"},
    {"key": "posts.manage", "label": "مدیریت اخبار و اطلاعیه‌ها", "group": "محتوا"},
    {"key": "events.manage", "label": "ایجاد و ویرایش رویدادها و فرم‌ساز", "group": "رویداد"},
    {"key": "registrations.manage", "label": "مدیریت ثبت‌نام و حضور شرکت‌کنندگان", "group": "رویداد"},
    {"key": "campaigns.manage", "label": "ایجاد و مدیریت پویش‌های نذورات", "group": "مالی"},
    {"key": "payments.view", "label": "مشاهده تراکنش‌های پرداخت", "group": "مالی"},
    {"key": "reports.view", "label": "مشاهده گزارش‌های مالی و تحلیلی", "group": "گزارش"},
    {"key": "reports.export", "label": "خروجی اکسل (CSV) تراکنش‌ها", "group": "گزارش"},
    {"key": "media.manage", "label": "آپلود و مدیریت کتابخانه رسانه", "group": "محتوا"},
    {"key": "submissions.manage", "label": "پاسخ و رسیدگی به پیام‌های مهمان و اعضا", "group": "ارتباطات"},
    {"key": "users.manage", "label": "مشاهده و مدیریت کاربران عضو", "group": "کاربران"},
    {"key": "admins.manage", "label": "مدیریت مدیران و سطوح دسترسی", "group": "امنیت"},
    {"key": "system.backup", "label": "مشاهده لاگ وقایع و دانلود بکاپ", "group": "امنیت"},
]

VALID_PERMISSION_KEYS = {p["key"] for p in ALL_PERMISSIONS}

ROLE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "superadmin": {
        "key": "superadmin",
        "label": "مدیر کل (دسترسی کامل)",
        "description": "دسترسی نامحدود به تمام بخش‌ها، تنظیمات امنیتی، مدیریت مدیران و بکاپ",
        "permissions": ["*"],
    },
    "site_manager": {
        "key": "site_manager",
        "label": "مدیر اجرایی سایت",
        "description": "مدیریت کامل ظاهر سایت، اخبار، رویدادها، رسانه، پویش‌ها، کاربران و پیام‌ها (بدون دسترسی امنیتی و مدیران)",
        "permissions": [
            "dashboard.view",
            "settings.manage",
            "posts.manage",
            "events.manage",
            "registrations.manage",
            "campaigns.manage",
            "payments.view",
            "reports.view",
            "media.manage",
            "submissions.manage",
            "users.manage",
        ],
    },
    "editor": {
        "key": "editor",
        "label": "ویرایشگر محتوا و رویداد",
        "description": "انتشار اخبار، تعریف رویدادها، مدیریت ثبت‌نام‌ها، آپلود رسانه و رسیدگی به پیام‌ها",
        "permissions": [
            "dashboard.view",
            "posts.manage",
            "events.manage",
            "registrations.manage",
            "media.manage",
            "submissions.manage",
        ],
    },
    "accountant": {
        "key": "accountant",
        "label": "حسابدار و امور نذورات",
        "description": "مدیریت پویش‌های نذورات، بررسی تراکنش‌ها، مشاهده گزارش‌های مالی و دریافت خروجی اکسل",
        "permissions": [
            "dashboard.view",
            "campaigns.manage",
            "payments.view",
            "reports.view",
            "reports.export",
        ],
    },
    "moderator": {
        "key": "moderator",
        "label": "ناظر و پاسخگوی مردمی",
        "description": "بررسی و تغییر وضعیت پیام‌ها و درخواست‌های مهمان/عضو و ثبت حضور در رویدادها",
        "permissions": [
            "dashboard.view",
            "registrations.manage",
            "submissions.manage",
        ],
    },
}


def resolve_admin_permissions(admin_doc: Dict[str, Any]) -> List[str]:
    """Compute effective permission keys for an admin document."""
    role = admin_doc.get("role", "moderator")
    if role == "superadmin":
        return ["*"]
    custom = admin_doc.get("custom_permissions")
    if isinstance(custom, list):
        return [p for p in custom if p in VALID_PERMISSION_KEYS]
    role_def = ROLE_DEFINITIONS.get(role)
    if role_def:
        return list(role_def["permissions"])
    return []


def admin_has_permission(admin_doc: Dict[str, Any], permission: str) -> bool:
    perms = admin_doc.get("permissions") or resolve_admin_permissions(admin_doc)
    return "*" in perms or permission in perms
