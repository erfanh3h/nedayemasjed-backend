"""Dynamic site settings service controlled from the admin panel."""

from typing import Any, Dict
from pymongo.database import Database

from app.core.security import utc_now
from app.schemas.events import CustomFieldSchema
from app.schemas.settings import (
    CampaignCategoryItem,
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
            NavLinkItem(id="nav_quran", label="قرآن و ادعیه", path="/quran", visible=True, order=5),
            NavLinkItem(id="nav_media", label="آرشیو رسانه", path="/media", visible=True, order=6),
            NavLinkItem(id="nav_qa", label="پرسش و پاسخ", path="/qa", visible=True, order=7),
            NavLinkItem(id="nav_transparency", label="شفافیت مالی", path="/transparency", visible=True, order=8),
            NavLinkItem(id="nav_contact", label="ارتباط و پیگیری", path="/contact", visible=True, order=9),
        ],
        home_sections=[
            HomeSectionItem(id="sec_hero", type="hero", title="ندای مسجد", subtitle="", enabled=True, order=1, limit=1),
            HomeSectionItem(id="sec_prayer", type="prayer_times", title="اوقات شرعی امروز", subtitle="", enabled=True, order=2, limit=1),
            HomeSectionItem(id="sec_events", type="upcoming_events", title="رویدادها و مراسمات پیش‌رو", subtitle="ثبت‌نام آسان برای اعضا و مهمانان", enabled=True, order=3, limit=4),
            HomeSectionItem(id="sec_news", type="latest_news", title="تازه‌ترین اخبار ندای مسجد", subtitle="بازتاب فعالیت‌های فرهنگی و اجتماعی", enabled=True, order=4, limit=6),
            HomeSectionItem(id="sec_donations", type="quick_donations", title="پویش‌ها و نذورات مردمی", subtitle="مشارکت در امور خیر و عمران مسجد", enabled=True, order=5, limit=3),
            HomeSectionItem(id="sec_hadith", type="hadith_daily", title="کلام نور (حدیث روز)", subtitle="", enabled=True, order=6, limit=1),
            HomeSectionItem(id="sec_zikr", type="zikr_counter", title="صلوات‌شمار جمعی", subtitle="همراهی در ذکر جمعی نمازگزاران", enabled=True, order=7, limit=1),
            HomeSectionItem(id="sec_media", type="media_showcase", title="آرشیو صوت، تصویر و سخنرانی", subtitle="برگزیده فایل‌های رسانه‌ای مسجد", enabled=True, order=8, limit=4),
            HomeSectionItem(id="sec_figures", type="mosque_figures", title="امام جماعت، هیئت امنا و مسئولین مسجد", subtitle="جهت ارتباط مستقیم و هماهنگی برنامه‌ها", enabled=True, order=9, limit=6),
            HomeSectionItem(id="sec_qa", type="qa_highlights", title="پرسش و پاسخ", subtitle="پاسخ به سوالات متداول و ارسال پرسش جدید", enabled=True, order=10, limit=4),
        ],
        campaign_categories=[
            CampaignCategoryItem(id="cat_1", label="کمک مومنانه و خیریه", order=1),
            CampaignCategoryItem(id="cat_2", label="عمران و تجهیز مسجد", order=2),
            CampaignCategoryItem(id="cat_3", label="نذورات و اطعام", order=3),
            CampaignCategoryItem(id="cat_4", label="فعالیت‌های فرهنگی", order=4),
            CampaignCategoryItem(id="cat_5", label="امور عمومی", order=5),
        ],
        youth_join_fields=[
            CustomFieldSchema(name="y_birth_date", label="تاریخ تولد (شمسی)", field_type="date", required=False),
            CustomFieldSchema(name="y_age", label="سن / پایه تحصیلی", field_type="text", required=False),
            CustomFieldSchema(
                name="y_interest",
                label="علاقه‌مندی اصلی در کانون",
                field_type="select",
                required=False,
                options=["حلقه معرفتی", "ورزش و فوتسال", "سرود و هنر", "رباتیک و مهارت", "اردوها"],
            ),
            CustomFieldSchema(name="y_parent_mobile", label="شماره تماس ولی (اختیاری)", field_type="text", required=False),
        ],
        basij_join_fields=[
            CustomFieldSchema(
                name="b_department",
                label="بخش مورد علاقه برای همکاری",
                field_type="select",
                required=False,
                options=["حلقه صالحین", "گروه جهادی و محرومیت‌زدایی", "تربیت بدنی و ورزشی", "علمی و فرهنگی"],
            ),
            CustomFieldSchema(name="b_birth_date", label="تاریخ تولد / شروع همکاری (شمسی)", field_type="date", required=False),
            CustomFieldSchema(name="b_skill", label="مهارت یا تخصص قابل ارائه", field_type="text", required=False),
            CustomFieldSchema(name="b_note", label="توضیحات یا زمان حضور آزاد", field_type="textarea", required=False),
        ],
    )
    data = payload.model_dump()
    data["key"] = SETTINGS_KEY
    data["updated_at"] = utc_now().isoformat()
    return data


def _merge_defaults(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure older existing settings docs seamlessly inherit newly added schema defaults."""
    defaults = default_site_settings()
    for top_key in ("campaign_categories", "header_highlights", "youth_join_fields", "basij_join_fields"):
        if top_key not in doc or doc[top_key] is None:
            doc[top_key] = defaults[top_key]
    for non_empty_key in ("campaign_categories", "youth_join_fields", "basij_join_fields"):
        if not doc.get(non_empty_key):
            doc[non_empty_key] = defaults[non_empty_key]

    merged_theme = dict(defaults["theme"])
    merged_theme.update(doc.get("theme") or {})
    if merged_theme.get("announcement_enabled") and (
        "ندای مسجد" in str(merged_theme.get("announcement_text", ""))
        or "eitaa.com/nedayemasjed" in str(merged_theme.get("announcement_link", ""))
    ):
        merged_theme["announcement_enabled"] = False
        merged_theme["announcement_text"] = ""
        merged_theme["announcement_link"] = ""
    doc["theme"] = merged_theme

    merged_features = dict(defaults["features"])
    merged_features.update(doc.get("features") or {})
    merged_features.pop("enable_password_login", None)
    if merged_features.get("zikr_goal") == 14000:
        merged_features["zikr_goal"] = 124000
    if merged_features.get("card_holder_name") in ("", None, "پایگاه فرهنگی ندای مسجد"):
        merged_features["card_holder_name"] = "مسجد امام سجاد علیه السلام"
    doc["features"] = merged_features

    merged_contact = dict(defaults["contact"])
    merged_contact.update(doc.get("contact") or {})
    if merged_contact.get("footer_text") in (
        "",
        None,
        "تمامی حقوق متعلق به پایگاه فرهنگی ندای مسجد می‌باشد.",
        "تمامی حقوق متعلق به پایگاه فرهنگی ندای مسجد است.",
        "تمامی حقوق متعلق به ندای مسجد است.",
    ):
        merged_contact["footer_text"] = defaults["contact"]["footer_text"]
    doc["contact"] = merged_contact

    # Ensure /quran and /transparency nav links are present if not yet added
    navs = list(doc.get("navigation_links") or [])
    for required_path in ("/quran", "/transparency"):
        if not any(n.get("path") == required_path for n in navs):
            found_nav = next((n for n in defaults["navigation_links"] if n["path"] == required_path), None)
            if found_nav:
                navs.append(found_nav)
    doc["navigation_links"] = navs

    # Ensure newly introduced sections exist and upgrade legacy unmodified default section order
    existing_sections = [s for s in (doc.get("home_sections") or []) if s.get("type") != "eitaa_banner"]
    existing_types = {s.get("type") for s in existing_sections}
    for def_sec in defaults["home_sections"]:
        if def_sec["type"] not in existing_types:
            existing_sections.append(def_sec)
    legacy_order = [
        "hero",
        "prayer_times",
        "hadith_daily",
        "quick_donations",
        "upcoming_events",
        "latest_news",
        "mosque_figures",
        "zikr_counter",
        "qa_highlights",
        "media_showcase",
    ]
    current_sorted_types = [s.get("type") for s in sorted(existing_sections, key=lambda x: x.get("order", 0))]
    if current_sorted_types == legacy_order:
        priority_map = {s["type"]: s["order"] for s in defaults["home_sections"]}
        for sec in existing_sections:
            if sec.get("type") in priority_map:
                sec["order"] = priority_map[sec["type"]]
    doc["home_sections"] = existing_sections
    return doc


def get_site_settings(db: Database, public_only: bool = False) -> Dict[str, Any]:
    """Fetch site settings, initializing defaults if missing."""
    doc = db.site_settings.find_one({"key": SETTINGS_KEY})
    if not doc:
        doc = default_site_settings()
        db.site_settings.insert_one(doc.copy())
    else:
        doc = _merge_defaults(dict(doc))
    doc.pop("_id", None)
    if public_only:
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
