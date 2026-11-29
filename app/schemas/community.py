"""Schemas for mosque figures, youth hub programs, and daily hadiths."""

from typing import Optional
from pydantic import BaseModel, Field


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
    category: str = Field(default="حلقه معرفت", min_length=1, max_length=60)
    description: str = Field(default="", max_length=800)
    schedule: str = Field(default="", max_length=150)
    mentor_name: str = Field(default="", max_length=100)
    badge: str = Field(default="نوجوانان", max_length=40)
    cover_image_url: str = Field(default="", max_length=300)
    action_label: str = Field(default="مشاهده و ثبت‌نام", max_length=60)
    action_url: str = Field(default="/events", max_length=250)
    is_active: bool = True
    order: int = 0


class HadithUpsert(BaseModel):
    text_ar: str = Field(default="", max_length=800)
    text_fa: str = Field(..., min_length=3, max_length=1000)
    source: str = Field(default="", max_length=200)
    is_active: bool = True
