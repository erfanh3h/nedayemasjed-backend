"""Dynamic site configuration schemas controlled entirely from the admin panel."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.events import CustomFieldSchema


class NavLinkItem(BaseModel):
    id: str
    label: str = Field(..., min_length=1, max_length=60)
    path: str = Field(..., min_length=1, max_length=200)
    visible: bool = True
    open_new_tab: bool = False
    order: int = 0


class HomeSectionItem(BaseModel):
    id: str
    type: Literal[
        "hero",
        "announcement",
        "prayer_times",
        "quick_donations",
        "upcoming_events",
        "latest_news",
        "mosque_figures",
        "hadith_daily",
        "media_showcase",
        "zikr_counter",
        "qa_highlights",
        "eitaa_banner",
        "custom_banner",
    ]
    title: str = ""
    subtitle: str = ""
    enabled: bool = True
    order: int = 0
    limit: int = 6


class CampaignCategoryItem(BaseModel):
    id: str
    label: str = Field(..., min_length=1, max_length=60)
    order: int = 0


class HeaderHighlightItem(BaseModel):
    id: str
    title: str = Field(..., min_length=1, max_length=120)
    url: str = Field(..., min_length=1, max_length=240)
    badge: str = Field(default="ویژه", max_length=30)
    enabled: bool = True


class ThemeSettings(BaseModel):
    primary_color: str = "#0f766e"
    accent_color: str = "#d4a847"
    default_mode: Literal["light", "dark"] = "light"
    hero_title: str = "پایگاه فرهنگی و اطلاع‌رسانی ندای مسجد"
    hero_subtitle: str = "پوشش اخبار، برنامه‌های فرهنگی، مراسمات مذهبی، نذورات و فعالیت‌های مردمی مسجد"
    hero_image_url: str = ""
    hero_cta_text: str = "مشاهده رویدادها"
    hero_cta_link: str = "/events"
    secondary_cta_text: str = "حمایت و نذورات"
    secondary_cta_link: str = "/donations"
    announcement_enabled: bool = False
    announcement_text: str = ""
    announcement_link: str = ""


class ContactSettings(BaseModel):
    address: str = "مسجد جامع — پایگاه فرهنگی ندای مسجد"
    phone: str = "021-00000000"
    mobile: str = "09120000000"
    email: str = "info@nedayemasjed.ir"
    eitaa_id: str = "@nedayemasjed"
    eitaa_channel_url: str = "https://eitaa.com/nedayemasjed"
    footer_text: str = "تمامی حقوق متعلق به پایگاه فرهنگی ندای مسجد می‌باشد."


class PrayerTimesSettings(BaseModel):
    city: str = "قم"
    fajr: str = "05:18"
    sunrise: str = "06:46"
    dhuhr: str = "12:03"
    asr: str = "15:10"
    maghrib: str = "17:38"
    isha: str = "18:45"
    note: str = "محاسبه خودکار اوقات شرعی بر اساس استان انتخابی کاربر"


class FeatureSettings(BaseModel):
    allow_guest_donations: bool = True
    allow_guest_event_registration: bool = True
    allow_guest_submissions: bool = True
    enable_user_registration: bool = True
    enable_otp_login: bool = True
    enable_password_login: bool = True
    enable_direct_gateway: bool = False
    direct_gateway_note: str = "درگاه پرداخت مستقیم بانکی هنوز متصل نشده است (به‌زودی فعال می‌شود)"
    active_payment_gateway: Literal["sandbox", "zarinpal", "zibal"] = "sandbox"
    zarinpal_merchant_id: str = ""
    zibal_merchant_id: str = ""
    enable_card_transfer: bool = True
    card_number: str = "6037997750024359"
    card_holder_name: str = "پایگاه فرهنگی ندای مسجد"
    sms_provider: Literal["sandbox", "ippanel", "kavenegar", "smsir"] = "sandbox"
    sms_api_key: str = ""
    sms_pattern_code: str = ""
    sms_originator: str = "+983000505"
    zikr_enabled: bool = True
    zikr_title: str = "صلوات‌شمار جمعی ندای مسجد"
    zikr_phrase: str = "اللّهُمَّ صَلِّ عَلَی مُحَمَّدٍ وَ آلِ مُحَمَّدٍ"
    zikr_goal: int = 14000
    quran_enabled: bool = True
    quran_translation: Literal["fa.makarem", "fa.ansarian"] = "fa.makarem"
    quran_default_surah: int = 1
    quran_show_audio: bool = True
    youth_enabled: bool = True
    youth_title: str = "باشگاه فرهنگی و معرفتی نوجوانان"
    youth_subtitle: str = "برنامه‌های ویژه نوجوانان و جوانان مسجد — اردو، حلقه معرفت، مهارت‌آموزی و خادمی"
    youth_age_range: str = "۱۲ تا ۱۸ سال"
    basij_enabled: bool = True
    basij_title: str = "پایگاه مقاومت بسیج مسجد"
    basij_subtitle: str = "حلقه‌های صالحین، اردوهای جهادی، کمک مومنانه، پایگاه ورزشی و خدمات محله‌ای"


class SiteSettingsPayload(BaseModel):
    site_name: str = Field(default="ندای مسجد", min_length=1, max_length=100)
    site_subtitle: str = Field(default="رسانه رسمی مسجد و فعالیت‌های فرهنگی و اجتماعی", max_length=200)
    seo_description: str = Field(default="پایگاه رسمی ندای مسجد — اخبار، مراسمات، نذورات آنلاین و آرشیو رسانه‌ای", max_length=300)
    logo_url: str = ""
    favicon_url: str = ""
    theme: ThemeSettings = Field(default_factory=ThemeSettings)
    contact: ContactSettings = Field(default_factory=ContactSettings)
    prayer_times: PrayerTimesSettings = Field(default_factory=PrayerTimesSettings)
    features: FeatureSettings = Field(default_factory=FeatureSettings)
    navigation_links: List[NavLinkItem] = Field(default_factory=list)
    home_sections: List[HomeSectionItem] = Field(default_factory=list)
    campaign_categories: List[CampaignCategoryItem] = Field(default_factory=list)
    header_highlights: List[HeaderHighlightItem] = Field(default_factory=list)
    youth_join_fields: List[CustomFieldSchema] = Field(default_factory=list)
    basij_join_fields: List[CustomFieldSchema] = Field(default_factory=list)
    custom_css: str = ""


class SiteSettingsPatch(BaseModel):
    site_name: Optional[str] = None
    site_subtitle: Optional[str] = None
    seo_description: Optional[str] = None
    logo_url: Optional[str] = None
    favicon_url: Optional[str] = None
    theme: Optional[ThemeSettings] = None
    contact: Optional[ContactSettings] = None
    prayer_times: Optional[PrayerTimesSettings] = None
    features: Optional[FeatureSettings] = None
    navigation_links: Optional[List[NavLinkItem]] = None
    home_sections: Optional[List[HomeSectionItem]] = None
    campaign_categories: Optional[List[CampaignCategoryItem]] = None
    header_highlights: Optional[List[HeaderHighlightItem]] = None
    youth_join_fields: Optional[List[CustomFieldSchema]] = None
    basij_join_fields: Optional[List[CustomFieldSchema]] = None
    custom_css: Optional[str] = None
