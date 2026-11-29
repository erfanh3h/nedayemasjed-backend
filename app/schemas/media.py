"""Local media metadata schemas."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class MediaUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=180)
    category: Optional[Literal["general", "speech", "gallery", "banner", "document"]] = None
    description: Optional[str] = Field(default=None, max_length=400)
    is_public_gallery: Optional[bool] = None
