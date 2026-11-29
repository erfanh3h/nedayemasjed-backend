"""Religious & cultural Q&A (پرسش و پاسخ) schemas."""

from typing import Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_mobile


class FaqAskRequest(BaseModel):
    question: str = Field(..., min_length=5, max_length=600)
    category: str = Field(default="احکام و معارف", max_length=60)
    guest_name: Optional[str] = Field(default=None, max_length=100)
    guest_mobile: Optional[str] = None

    @field_validator("guest_mobile")
    @classmethod
    def validate_guest_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return normalize_mobile(v)


class FaqAdminUpsert(BaseModel):
    question: str = Field(..., min_length=3, max_length=600)
    answer: str = Field(default="", max_length=3000)
    category: str = Field(default="احکام و معارف", max_length=60)
    is_published: bool = True
    is_featured: bool = False
