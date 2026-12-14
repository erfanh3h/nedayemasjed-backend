"""Schemas for mosque figures, youth hub, Basij programs, program enrollments, and daily hadiths."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_mobile
from app.services.tag_service import normalize_tags


class MosqueFigureUpsert(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    role_title: str = Field(..., min_length=2, max_length=120)
    bio: str = Field(default="", max_length=600)
    photo_url: str = Field(default="", max_length=300)
    phone: str = Field(default="", max_length=40)
    mobile: str = Field(default="", max_length=40)
    eitaa_id: str = Field(default="", max_length=60)
    office_hours: str = Field(default="", max_length=150)
    is_active: bool = True
    show_on_home: bool = True
    order: int = 0


class YouthProgramUpsert(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    category: str = Field(default="معرفتی و قرآنی", min_length=1, max_length=60)
    description: str = Field(default="", max_length=800)
    event_date: str = Field(default="", max_length=80)
    schedule: str = Field(default="", max_length=150)
    mentor_name: str = Field(default="", max_length=100)
    badge: str = Field(default="نوجوانان", max_length=40)
    cover_image_url: str = Field(default="", max_length=300)
    action_label: str = Field(default="اعلام آمادگی / ثبت‌نام", max_length=60)
    action_url: str = Field(default="", max_length=250)
    linked_event_slug: str = Field(default="", max_length=220)
    tags: List[str] = Field(default_factory=list)
    is_active: bool = True
    order: int = 0

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)


class BasijProgramUpsert(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    category: str = Field(default="حلقه صالحین", min_length=1, max_length=60)
    description: str = Field(default="", max_length=800)
    event_date: str = Field(default="", max_length=80)
    schedule: str = Field(default="", max_length=150)
    coordinator_name: str = Field(default="", max_length=100)
    badge: str = Field(default="بسیج", max_length=40)
    cover_image_url: str = Field(default="", max_length=300)
    action_label: str = Field(default="اعلام آمادگی / عضویت", max_length=60)
    action_url: str = Field(default="", max_length=250)
    linked_event_slug: str = Field(default="", max_length=220)
    tags: List[str] = Field(default_factory=list)
    is_active: bool = True
    order: int = 0

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)


class ProgramEnrollRequest(BaseModel):
    guest_name: Optional[str] = Field(default=None, max_length=100)
    guest_mobile: Optional[str] = None
    note: str = Field(default="", max_length=400)
    opt_in_membership: bool = True

    @field_validator("guest_mobile")
    @classmethod
    def validate_guest_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return normalize_mobile(v)


class HadithUpsert(BaseModel):
    text_ar: str = Field(default="", max_length=800)
    text_fa: str = Field(..., min_length=3, max_length=1000)
    source: str = Field(default="", max_length=200)
    tags: List[str] = Field(default_factory=list)
    is_active: bool = True
    is_pinned_today: bool = False

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)


class DevotionalTextUpsert(BaseModel):
    collection: Literal["nahj", "sahifa", "mafatih"]
    category: str = Field(default="عمومی", max_length=100)
    title: str = Field(..., min_length=2, max_length=200)
    text_ar: str = Field(default="", max_length=4000)
    text_fa: str = Field(..., min_length=3, max_length=5000)
    source: str = Field(default="", max_length=200)
    tags: List[str] = Field(default_factory=list)
    order: int = 0
    is_active: bool = True

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)
