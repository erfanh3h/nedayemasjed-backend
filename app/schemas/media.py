"""Local media metadata schemas."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.services.tag_service import normalize_tags

MediaCategoryType = Literal[
    "general",
    "speech",
    "gallery",
    "banner",
    "document",
    "quran",
    "maddahi",
    "youth",
    "basij",
    "video_report",
]


class MediaUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=180)
    category: Optional[MediaCategoryType] = None
    description: Optional[str] = Field(default=None, max_length=400)
    is_public_gallery: Optional[bool] = None
    tags: Optional[List[str]] = None

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        if v is None:
            return None
        return normalize_tags(v)
