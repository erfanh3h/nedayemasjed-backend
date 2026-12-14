"""News, announcements, and Eitaa-linked channel-style post schemas."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.services.tag_service import normalize_tags


class PostAttachment(BaseModel):
    id: str = ""
    url: str = Field(..., min_length=1, max_length=500)
    title: str = Field(default="", max_length=200)
    original_filename: str = Field(default="", max_length=255)
    file_type: Literal["image", "audio", "video", "document", "file"] = "file"
    mime_type: str = Field(default="application/octet-stream", max_length=140)
    size_bytes: int = Field(default=0, ge=0)
    caption: str = Field(default="", max_length=300)


PostCategoryType = str


class PostCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    slug: Optional[str] = Field(default=None, max_length=220)
    summary: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1)
    category: str = Field(default="news", min_length=1, max_length=60)
    cover_image_url: str = ""
    attachments: List[PostAttachment] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    eitaa_message_url: str = ""
    is_pinned: bool = False
    is_published: bool = True
    show_in_header: bool = False

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)


class PostUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    slug: Optional[str] = Field(default=None, max_length=220)
    summary: Optional[str] = Field(default=None, max_length=500)
    content: Optional[str] = None
    category: Optional[str] = Field(default=None, min_length=1, max_length=60)
    cover_image_url: Optional[str] = None
    attachments: Optional[List[PostAttachment]] = None
    tags: Optional[List[str]] = None
    eitaa_message_url: Optional[str] = None
    is_pinned: Optional[bool] = None
    is_published: Optional[bool] = None
    show_in_header: Optional[bool] = None

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        if v is None:
            return None
        return normalize_tags(v)
