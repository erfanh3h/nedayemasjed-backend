"""Role-based access control (RBAC) permission definitions for the Admin Panel."""

from typing import Any, Dict, List

ALL_PERMISSIONS: List[Dict[str, str]] = [
    {"key": "dashboard.view", "label": "مشاهده داشبورد و آمار کلی", "group": "عمومی"},
    {"key": "settings.manage", "label": "تنظیمات سایت، ظاهر، منو و چیدمان", "group": "پیکربندی"},
    {"key": "posts.manage", "label": "ایجاد و مدیریت اخبار و اطلاعیه‌ها", "group": "محتوا"},
    {"key": "categories.manage", "label": "ایجاد و مدیریت دسته‌بندی‌ها (اخبار، رویداد، نذورات)", "group": "محتوا"},
    {"key": "events.manage", "label": "مدیریت رویدادها و فرم‌ساز ثبت‌نام", "group": "رویدادها"},
    {"key": "registrations.manage", "label": "مشاهده و تایید ثبت‌نام‌ها و حضور و غیاب", "group": "رویدادها"},
    {"key": "youth.manage", "label": "مدیریت برنامه‌ها و ثبت‌نام‌های کانون نوجوانان", "group": "تشکل‌ها"},
    {"key": "basij.manage", "label": "مدیریت برنامه‌ها و ثبت‌نام‌های پایگاه بسیج", "group": "تشکل‌ها"},
    {"key": "campaigns.manage", "label": "مدیریت پویش‌های نذورات و کمک مومنانه", "group": "مالی"},
    {"key": "payments.view", "label": "مشاهده تاریخچه تراکنش‌ها و واریزی‌ها", "group": "مالی"},
    {"key": "payments.cash", "label": "ثبت پرداخت نقدی حضوری در مسجد", "group": "مالی"},
    {"key": "payments.review", "label": "تایید، رد و ویرایش مبلغ فیش‌های کارت به کارت", "group": "مالی"},
    {"key": "reports.view", "label": "مشاهده گزارش‌های تحلیلی و شفافیت مالی", "group": "گزارش‌ها"},
    {"key": "reports.export", "label": "خروجی CSV و Excel از پرداخت‌ها و ثبت‌نام‌ها", "group": "گزارش‌ها"},
    {"key": "media.manage", "label": "آپلود و مدیریت کتابخانه رسانه", "group": "محتوا"},
    {"key": "submissions.manage", "label": "رسیدگی به پیام‌ها، سوالات شرعی و پرسش‌های متداول", "group": "ارتباطات"},
    {"key": "figures.manage", "label": "مدیریت مسئولین مسجد، حدیث روز و محتوای معنوی", "group": "ارتباطات"},
    {"key": "users.manage", "label": "مشاهده و مدیریت کاربران عضو", "group": "کاربران"},
    {"key": "messages.send", "label": "ارسال پیام مستقیم به پنل کاربران", "group": "کاربران"},
    {"key": "admins.manage", "label": "مدیریت مدیران و سطوح دسترسی", "group": "امنیت"},
    {"key": "audit.view", "label": "مشاهده گزارش فعالیت و لاگ مدیران", "group": "امنیت"},
    {"key": "system.backup", "label": "مدیریت نسخه‌های پشتیبان و بازیابی سیستم", "group": "امنیت"},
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
        "description": "مدیریت ظاهر سایت، اخبار، دسته‌بندی‌ها، رویدادها، نوجوانان، بسیج، رسانه، پویش‌ها و کاربران",
        "permissions": [
            "dashboard.view",
            "settings.manage",
            "posts.manage",
            "categories.manage",
            "events.manage",
            "registrations.manage",
            "youth.manage",
            "basij.manage",
            "campaigns.manage",
            "payments.view",
            "payments.cash",
            "payments.review",
            "reports.view",
            "reports.export",
            "media.manage",
            "submissions.manage",
            "figures.manage",
            "users.manage",
            "messages.send",
            "audit.view",
        ],
    },
    "editor": {
        "key": "editor",
        "label": "ویرایشگر محتوا و رویداد",
        "description": "انتشار اخبار، دسته‌بندی‌ها، رویدادها، برنامه‌های نوجوانان/بسیج، رسانه و پاسخگویی به پیام‌ها",
        "permissions": [
            "dashboard.view",
            "posts.manage",
            "categories.manage",
            "events.manage",
            "registrations.manage",
            "youth.manage",
            "basij.manage",
            "media.manage",
            "submissions.manage",
            "figures.manage",
        ],
    },
    "news_editor": {
        "key": "news_editor",
        "label": "خبرنگار و مدیر اخبار",
        "description": "انتشار اخبار و اطلاعیه‌ها، مدیریت دسته‌بندی خبر و آپلود رسانه",
        "permissions": [
            "dashboard.view",
            "posts.manage",
            "categories.manage",
            "media.manage",
        ],
    },
    "events_coordinator": {
        "key": "events_coordinator",
        "label": "مسئول برگزاری رویدادها",
        "description": "تعریف رویداد، مدیریت مهلت ثبت‌نام، دسته‌بندی رویدادها و پیگیری ثبت‌نام‌کنندگان",
        "permissions": [
            "dashboard.view",
            "events.manage",
            "registrations.manage",
            "categories.manage",
            "reports.export",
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
        "description": "مدیریت پویش‌های نذورات، ثبت پرداخت نقدی، تایید/ویرایش فیش‌های کارت به کارت، گزارش‌های مالی و اکسل",
        "permissions": [
            "dashboard.view",
            "campaigns.manage",
            "categories.manage",
            "payments.view",
            "payments.cash",
            "payments.review",
            "reports.view",
            "reports.export",
        ],
    },
    "cashier": {
        "key": "cashier",
        "label": "مسئول صندوق و پرداخت نقدی",
        "description": "ثبت سریع نذورات نقدی حضوری و مشاهده تراکنش‌های روزانه بدون دسترسی به حذف پویش‌ها",
        "permissions": [
            "dashboard.view",
            "payments.view",
            "payments.cash",
        ],
    },
    "auditor": {
        "key": "auditor",
        "label": "بازرس و ناظر گزارش‌ها",
        "description": "مشاهده گزارش‌های شفافیت مالی، تاریخچه تراکنش‌ها، خروجی اکسل و گزارش فعالیت مدیران (فقط خواندنی)",
        "permissions": [
            "dashboard.view",
            "payments.view",
            "reports.view",
            "reports.export",
            "audit.view",
        ],
    },
    "moderator": {
        "key": "moderator",
        "label": "ناظر و پاسخگوی مردمی",
        "description": "بررسی پیام‌ها، سوالات شرعی، ارسال پیام به کاربران و ثبت حضور در رویدادها",
        "permissions": [
            "dashboard.view",
            "registrations.manage",
            "submissions.manage",
            "messages.send",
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
