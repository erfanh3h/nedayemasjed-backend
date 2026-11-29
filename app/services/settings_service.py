"""Dynamic site settings service controlled from the admin panel."""

from typing import Any, Dict
from pymongo.database import Database

from app.core.security import utc_now
from app.schemas.settings import (
    HomeSectionItem,
    NavLinkItem,
    SiteSettingsPatch,
    SiteSettingsPayload,
)

SETTINGS_KEY = "global_site_settings"


def default_site_settings() -> Dict[str, Any]:
    """Build default site configuration for ندای مسجد."""
    payload = SiteSettingsPayload(
        navigation_links=[
            NavLinkItem(id="nav_home", label="صفحه اصلی", path="/", visible=True, order=1),
            NavLinkItem(id="nav_news", label="اخبار و اطلاعیه‌ها", path="/news", visible=True, order=2),
            NavLinkItem(id="nav_events", label="رویدادها و مراسمات", path="/events", visible=True, order=3),
            NavLinkItem(id="nav_donations", label="نذورات و حمایت", path="/donations", visible=True, order=4),
            NavLinkItem(id="nav_media", label="آرشیو رسانه", path="/media", visible=True, order=5),
            NavLinkItem(id="nav_contact", label="ارتباط و درخواست‌ها", path="/contact", visible=True, order=6),
        ],
        home_sections=[
            HomeSectionItem(id="sec_hero", type="hero", title="ندای مسجد", subtitle="", enabled=True, order=1, limit=1),
            HomeSectionItem(id="sec_prayer", type="prayer_times", title="اوقات شرعی امروز", subtitle="", enabled=True, order=2, limit=1),
            HomeSectionItem(id="sec_donations", type="quick_donations", title="پویش‌ها و نذورات مردمی", subtitle="مشارکت در امور خیر و عمران مسجد", enabled=True, order=3, limit=3),
            HomeSectionItem(id="sec_events", type="upcoming_events", title="رویدادها و مراسمات پیش‌رو", subtitle="ثبت‌نام آسان برای اعضا و مهمانان", enabled=True, order=4, limit=4),
            HomeSectionItem(id="sec_news", type="latest_news", title="تازه‌ترین اخبار ندای مسجد", subtitle="بازتاب فعالیت‌های فرهنگی و اجتماعی", enabled=True, order=5, limit=6),
            HomeSectionItem(id="sec_media", type="media_showcase", title="آرشیو صوت، تصویر و سخنرانی", subtitle="برگزیده فایل‌های رسانه‌ای مسجد", enabled=True, order=6, limit=4),
            HomeSectionItem(id="sec_eitaa", type="eitaa_banner", title="کانال رسمی ندای مسجد در ایتا", subtitle="برای دریافت سریع‌ترین اطلاعیه‌ها به @nedayemasjed بپیوندید", enabled=True, order=7, limit=1),
        ],
    )
    data = payload.model_dump()
    data["key"] = SETTINGS_KEY
    data["updated_at"] = utc_now().isoformat()
    return data


def get_site_settings(db: Database, public_only: bool = False) -> Dict[str, Any]:
    """Fetch site settings, initializing defaults if missing."""
    doc = db.site_settings.find_one({"key": SETTINGS_KEY})
    if not doc:
        doc = default_site_settings()
        db.site_settings.insert_one(doc.copy())
    doc.pop("_id", None)
    if public_only:
        # Strip private merchant / SMS secrets from public response
        features = dict(doc.get("features", {}))
        features.pop("zarinpal_merchant_id", None)
        features.pop("zibal_merchant_id", None)
        features.pop("sms_api_key", None)
        doc["features"] = features
    return doc


def update_site_settings(db: Database, patch: SiteSettingsPatch) -> Dict[str, Any]:
    """Partially update site settings from the admin panel."""
    current = get_site_settings(db, public_only=False)
    updates = patch.model_dump(exclude_unset=True)
    for key, val in updates.items():
        if val is not None:
            current[key] = val
    current["updated_at"] = utc_now().isoformat()
    db.site_settings.update_one({"key": SETTINGS_KEY}, {"$set": current}, upsert=True)
    current.pop("_id", None)
    return current
