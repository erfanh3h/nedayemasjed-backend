"""Event, dynamic registration form, and attendance schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_mobile
from app.services.tag_service import normalize_tags


class CustomFieldSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    label: str = Field(..., min_length=1, max_length=100)
    field_type: Literal["text", "number", "date", "date_range", "select", "checkbox", "textarea", "file", "image"] = "text"
    required: bool = False
    options: List[str] = Field(default_factory=list)
    placeholder: str = ""


class PollOptionSchema(BaseModel):
    id: Optional[str] = Field(default=None, max_length=60)
    text: str = Field(..., min_length=1, max_length=200)


EventCategoryType = str


class EventCreate(BaseModel):
    title: str = Field(default="", max_length=200)
    slug: Optional[str] = Field(default=None, max_length=220)
    summary: str = Field(default="", max_length=400)
    description: str = Field(default="")
    event_type: Literal["registration", "poll"] = "registration"
    category: str = Field(default="ceremony", min_length=1, max_length=60)
    location: str = Field(default="", max_length=200)
    start_at: str = Field(default="", max_length=60)
    end_at: str = Field(default="", max_length=60)
    registration_deadline: str = Field(default="", max_length=80)
    capacity: int = Field(default=0, ge=0)  # 0 = unlimited
    requires_auth: bool = False  # True = only logged-in users can register/act
    is_paid: bool = False
    price_toman: int = Field(default=0, ge=0)
    action_label: str = Field(default="ثبت‌نام در رویداد", max_length=80)
    cover_image_url: str = ""
    tags: List[str] = Field(default_factory=list)
    custom_fields: List[CustomFieldSchema] = Field(default_factory=list)
    poll_question: str = Field(default="", max_length=400)
    poll_options: List[PollOptionSchema] = Field(default_factory=list)
    poll_allow_multiple: bool = False
    poll_show_results: bool = True
    status: Literal["published", "draft", "closed"] = "published"
    is_featured: bool = False
    show_in_header: bool = False

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)


class EventUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    slug: Optional[str] = None
    summary: Optional[str] = None
    description: Optional[str] = None
    event_type: Optional[Literal["registration", "poll"]] = None
    category: Optional[str] = Field(default=None, min_length=1, max_length=60)
    location: Optional[str] = None
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    registration_deadline: Optional[str] = None
    capacity: Optional[int] = Field(default=None, ge=0)
    requires_auth: Optional[bool] = None
    is_paid: Optional[bool] = None
    price_toman: Optional[int] = Field(default=None, ge=0)
    action_label: Optional[str] = None
    cover_image_url: Optional[str] = None
    tags: Optional[List[str]] = None
    custom_fields: Optional[List[CustomFieldSchema]] = None
    poll_question: Optional[str] = Field(default=None, max_length=400)
    poll_options: Optional[List[PollOptionSchema]] = None
    poll_allow_multiple: Optional[bool] = None
    poll_show_results: Optional[bool] = None
    status: Optional[Literal["published", "draft", "closed"]] = None
    is_featured: Optional[bool] = None
    show_in_header: Optional[bool] = None

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        if v is None:
            return None
        return normalize_tags(v)


class PollVoteRequest(BaseModel):
    option_ids: List[str] = Field(..., min_length=1)
    voter_token: Optional[str] = Field(default=None, max_length=120)


class EventRegistrationRequest(BaseModel):
    guest_name: Optional[str] = Field(default=None, max_length=100)
    guest_mobile: Optional[str] = None
    note: str = Field(default="", max_length=500)
    answers: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("guest_mobile")
    @classmethod
    def validate_guest_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return normalize_mobile(v)


class EventRegistrationStatusUpdate(BaseModel):
    status: Literal["confirmed", "pending_payment", "cancelled", "checked_in"]
