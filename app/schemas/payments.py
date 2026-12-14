"""Donation campaign, card-to-card receipt, and payment transaction schemas."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_mobile
from app.services.tag_service import normalize_tags


class CampaignCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    slug: Optional[str] = Field(default=None, max_length=220)
    description: str = Field(default="")
    category: str = Field(default="کمک مومنانه و خیریه", min_length=1, max_length=60)
    cover_image_url: str = ""
    goal_amount_toman: int = Field(default=0, ge=0)
    is_unlimited: bool = False
    preset_amounts: List[int] = Field(default_factory=lambda: [50000, 100000, 200000, 500000])
    allow_guest: bool = True
    is_active: bool = True
    is_featured: bool = False
    show_in_header: bool = False
    tags: List[str] = Field(default_factory=list)

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        return normalize_tags(v)


class CampaignUpdate(BaseModel):
    title: Optional[str] = None
    slug: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = Field(default=None, min_length=1, max_length=60)
    cover_image_url: Optional[str] = None
    goal_amount_toman: Optional[int] = Field(default=None, ge=0)
    collected_amount_toman: Optional[int] = Field(default=None, ge=0)
    is_unlimited: Optional[bool] = None
    preset_amounts: Optional[List[int]] = None
    allow_guest: Optional[bool] = None
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None
    show_in_header: Optional[bool] = None
    tags: Optional[List[str]] = None

    @field_validator("tags", mode="before")
    @classmethod
    def _clean_tags(cls, v):
        if v is None:
            return None
        return normalize_tags(v)


class PaymentInitiateRequest(BaseModel):
    purpose: Literal["donation", "event"] = "donation"
    target_id: str = Field(..., min_length=1)
    amount_toman: int = Field(..., ge=1000, le=500000000)
    description: str = Field(default="", max_length=300)
    guest_name: Optional[str] = Field(default=None, max_length=100)
    guest_mobile: Optional[str] = None
    is_anonymous_public: bool = False
    callback_url: Optional[str] = None

    @field_validator("guest_mobile")
    @classmethod
    def validate_guest_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return normalize_mobile(v)


class PaymentVerifyRequest(BaseModel):
    authority: str = Field(..., min_length=3)
    status: Literal["OK", "NOK"] = "OK"
    ref_id: Optional[str] = None


class CardPaymentReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    admin_note: str = Field(default="", max_length=500)


class CardPaymentEditRequest(BaseModel):
    """Edit amount, status (approve/reject), reference, or note of a card-to-card payment."""

    amount_toman: Optional[int] = Field(default=None, ge=1000, le=500000000)
    status: Optional[Literal["paid", "pending_review", "failed"]] = None
    admin_note: Optional[str] = Field(default=None, max_length=500)
    ref_id: Optional[str] = Field(default=None, max_length=80)


class CashPaymentCreateRequest(BaseModel):
    """In-person cash donation / payment recorded by an authorized mosque admin."""

    purpose: Literal["donation", "event"] = "donation"
    target_id: str = Field(..., min_length=1)
    amount_toman: int = Field(..., ge=1000, le=500000000)
    donor_name: str = Field(default="خیر محترم (پرداخت حضوری)", max_length=100)
    donor_mobile: Optional[str] = Field(default=None, max_length=20)
    receipt_number: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=300)
    is_anonymous_public: bool = False
    payment_date: Optional[str] = Field(default=None, max_length=32)

    @field_validator("payment_date")
    @classmethod
    def validate_payment_date(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        val = v.strip()[:10]
        import re as _re
        if not _re.match(r"^\d{4}-\d{2}-\d{2}$", val):
            raise ValueError("فرمت تاریخ پرداخت باید YYYY-MM-DD باشد.")
        return val

    @field_validator("donor_mobile")
    @classmethod
    def validate_donor_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return normalize_mobile(v)
