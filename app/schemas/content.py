"""News, announcements, and Eitaa-linked content schemas."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class PostCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    slug: Optional[str] = Field(default=None, max_length=220)
    summary: str = Field(default="", max_length=500)
    content: str = Field(..., min_length=1)
    category: Literal["news", "announcement", "speech", "cultural", "eitaa"] = "news"
    cover_image_url: str = ""
    tags: List[str] = Field(default_factory=list)
    eitaa_message_url: str = ""
    is_pinned: bool = False
    is_published: bool = True
    show_in_header: bool = False


class PostUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    slug: Optional[str] = Field(default=None, max_length=220)
    summary: Optional[str] = Field(default=None, max_length=500)
    content: Optional[str] = None
    category: Optional[Literal["news", "announcement", "speech", "cultural", "eitaa"]] = None
    cover_image_url: Optional[str] = None
    tags: Optional[List[str]] = None
    eitaa_message_url: Optional[str] = None
    is_pinned: Optional[bool] = None
    is_published: Optional[bool] = None
    show_in_header: Optional[bool] = None
