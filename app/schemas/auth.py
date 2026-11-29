"""Authentication and user profile schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_mobile


class UserRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    mobile: str
    password: str = Field(..., min_length=6, max_length=128)
    email: Optional[str] = Field(default=None, max_length=120)
    is_youth_member: bool = False
    is_basij_member: bool = False
    youth_track: Optional[str] = Field(default=None, max_length=100)
    basij_unit: Optional[str] = Field(default=None, max_length=100)

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, v: str) -> str:
        return normalize_mobile(v)


class UserLoginRequest(BaseModel):
    mobile: str
    password: str = Field(..., min_length=1)

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, v: str) -> str:
        return normalize_mobile(v)


class OtpRequestSchema(BaseModel):
    mobile: str

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, v: str) -> str:
        return normalize_mobile(v)


class OtpVerifySchema(BaseModel):
    mobile: str
    code: str = Field(..., min_length=4, max_length=8)
    full_name: Optional[str] = Field(default=None, max_length=100)

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, v: str) -> str:
        return normalize_mobile(v)


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    email: Optional[str] = Field(default=None, max_length=120)
    is_youth_member: Optional[bool] = None
    is_basij_member: Optional[bool] = None
    youth_track: Optional[str] = Field(default=None, max_length=100)
    basij_unit: Optional[str] = Field(default=None, max_length=100)
    youth_form_answers: Optional[Dict[str, Any]] = None
    basij_form_answers: Optional[Dict[str, Any]] = None


class UserAffiliationUpdate(BaseModel):
    is_youth_member: Optional[bool] = None
    is_basij_member: Optional[bool] = None
    youth_track: Optional[str] = Field(default=None, max_length=100)
    basij_unit: Optional[str] = Field(default=None, max_length=100)
    youth_form_answers: Optional[Dict[str, Any]] = None
    basij_form_answers: Optional[Dict[str, Any]] = None


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


AdminRoleType = Literal[
    "superadmin",
    "site_manager",
    "editor",
    "accountant",
    "moderator",
    "basij_manager",
    "youth_manager",
]


class AdminCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)
    role: AdminRoleType = "editor"
    custom_permissions: Optional[List[str]] = None


class AdminUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    role: Optional[AdminRoleType] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)
    custom_permissions: Optional[List[str]] = None
    reset_to_role_defaults: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)
