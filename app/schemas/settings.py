"""Dynamic site configuration schemas controlled entirely from the admin panel."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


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
        "media_showcase",
        "eitaa_banner",
        "custom_banner",
    ]
    title: str = ""
    subtitle: str = ""
    enabled: bool = True
    order: int = 0
    limit: int = 6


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
    announcement_enabled: bool = True
    announcement_text: str = "کانال رسمی ندای مسجد در پیام‌رسان ایتا: @nedayemasjed"
    announcement_link: str = "https://eitaa.com/nedayemasjed"


class ContactSettings(BaseModel):
    address: str = "مسجد جامع — پایگاه فرهنگی ندای مسجد"
    phone: str = "021-00000000"
    email: str = "info@nedayemasjed.ir"
    eitaa_id: str = "@nedayemasjed"
    eitaa_channel_url: str = "https://eitaa.com/nedayemasjed"
    footer_text: str = "تمامی حقوق متعلق به پایگاه فرهنگی ندای مسجد می‌باشد."


class PrayerTimesSettings(BaseModel):
    city: str = "تهران"
    fajr: str = "05:18"
    sunrise: str = "06:46"
    dhuhr: str = "12:03"
    asr: str = "15:10"
    maghrib: str = "17:38"
    isha: str = "18:45"
    note: str = "اوقات شرعی به افق شهر انتخاب‌شده (قابل ویرایش از پنل مدیریت)"


class FeatureSettings(BaseModel):
    allow_guest_donations: bool = True
    allow_guest_event_registration: bool = True
    allow_guest_submissions: bool = True
    enable_user_registration: bool = True
    enable_otp_login: bool = True
    enable_password_login: bool = True
    active_payment_gateway: Literal["sandbox", "zarinpal", "zibal"] = "sandbox"
    zarinpal_merchant_id: str = ""
    zibal_merchant_id: str = ""
    sms_provider: Literal["sandbox", "kavenegar", "smsir"] = "sandbox"
    sms_api_key: str = ""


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
    custom_css: Optional[str] = None
