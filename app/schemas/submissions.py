"""Public contact, prayer request, volunteer, and feedback submission schemas."""

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_mobile


class SubmissionCreate(BaseModel):
    type: Literal["contact", "prayer", "volunteer", "suggestion"] = "contact"
    subject: str = Field(..., min_length=2, max_length=160)
    message: str = Field(..., min_length=3, max_length=2000)
    guest_name: Optional[str] = Field(default=None, max_length=100)
    guest_mobile: Optional[str] = None

    @field_validator("guest_mobile")
    @classmethod
    def validate_guest_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return normalize_mobile(v)


class SubmissionUpdate(BaseModel):
    status: Optional[Literal["new", "in_progress", "resolved"]] = None
    admin_note: Optional[str] = Field(default=None, max_length=1000)
