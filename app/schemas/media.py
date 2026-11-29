"""Local media metadata schemas."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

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
