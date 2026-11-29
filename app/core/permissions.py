"""Granular RBAC roles and permissions for Nedayemasjed admin panel."""

from typing import Any, Dict, List

ALL_PERMISSIONS: List[Dict[str, str]] = [
    {"key": "dashboard.view", "label": "مشاهده داشبورد و آمار کلی", "group": "گزارش"},
    {"key": "settings.manage", "label": "تغییر تنظیمات، ظاهر، منوها و درگاه", "group": "سیستم"},
    {"key": "posts.manage", "label": "مدیریت اخبار، اطلاعیه‌ها، حدیث و متون دینی", "group": "محتوا"},
    {"key": "events.manage", "label": "ایجاد و ویرایش رویدادها و فرم‌ساز", "group": "رویداد"},
    {"key": "registrations.manage", "label": "مدیریت ثبت‌نام و حضور شرکت‌کنندگان", "group": "رویداد"},
    {"key": "youth.manage", "label": "مدیریت بخش نوجوانان و برنامه‌های آن", "group": "کانون‌ها"},
    {"key": "basij.manage", "label": "مدیریت بخش پایگاه بسیج و برنامه‌های آن", "group": "کانون‌ها"},
    {"key": "campaigns.manage", "label": "ایجاد و مدیریت پویش‌های نذورات", "group": "مالی"},
    {"key": "payments.view", "label": "مشاهده و بررسی تراکنش‌های پرداخت", "group": "مالی"},
    {"key": "reports.view", "label": "مشاهده گزارش‌های مالی و تحلیلی", "group": "گزارش"},
    {"key": "reports.export", "label": "خروجی اکسل (.xlsx) گزارش‌ها", "group": "گزارش"},
    {"key": "media.manage", "label": "آپلود و مدیریت کتابخانه رسانه", "group": "محتوا"},
    {"key": "submissions.manage", "label": "رسیدگی به پیام‌ها، سوالات و مسئولین مسجد", "group": "ارتباطات"},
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
        "description": "مدیریت ظاهر سایت، اخبار، رویدادها، نوجوانان، بسیج، رسانه، پویش‌ها و کاربران",
        "permissions": [
            "dashboard.view",
            "settings.manage",
            "posts.manage",
            "events.manage",
            "registrations.manage",
            "youth.manage",
            "basij.manage",
            "campaigns.manage",
            "payments.view",
            "reports.view",
            "reports.export",
            "media.manage",
            "submissions.manage",
            "users.manage",
        ],
    },
    "editor": {
        "key": "editor",
        "label": "ویرایشگر محتوا و رویداد",
        "description": "انتشار اخبار، رویدادها، برنامه‌های نوجوانان/بسیج، رسانه و پاسخگویی به پیام‌ها",
        "permissions": [
            "dashboard.view",
            "posts.manage",
            "events.manage",
            "registrations.manage",
            "youth.manage",
            "basij.manage",
            "media.manage",
            "submissions.manage",
        ],
    },
    "basij_manager": {
        "key": "basij_manager",
        "label": "مسئول پایگاه مقاومت بسیج",
        "description": "مدیریت اختصاصی برنامه‌ها، ثبت‌نام‌های بسیج، اخبار مرتبط و ارسال رسانه",
        "permissions": [
            "dashboard.view",
            "basij.manage",
            "registrations.manage",
            "posts.manage",
            "media.manage",
            "submissions.manage",
        ],
    },
    "youth_manager": {
        "key": "youth_manager",
        "label": "مسئول کانون نوجوانان",
        "description": "مدیریت اختصاصی برنامه‌ها، ثبت‌نام‌های نوجوانان، اخبار مرتبط و ارسال رسانه",
        "permissions": [
            "dashboard.view",
            "youth.manage",
            "registrations.manage",
            "posts.manage",
            "media.manage",
            "submissions.manage",
        ],
    },
    "accountant": {
        "key": "accountant",
        "label": "حسابدار و امور نذورات",
        "description": "مدیریت پویش‌های نذورات، تایید فیش‌های کارت به کارت، گزارش‌های مالی و خروجی اکسل",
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
        "description": "بررسی پیام‌ها و درخواست‌های مهمان/عضو و ثبت حضور در رویدادها",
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
