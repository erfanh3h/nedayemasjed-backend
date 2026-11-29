"""Local filesystem media upload, validation, and management on the same server."""

import uuid
from pathlib import Path
from typing import Any, Dict
from fastapi import HTTPException, UploadFile, status
from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import utc_now
from app.schemas.common import new_id

ALLOWED_MEDIA_TYPES = {
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".gif": "image",
    ".svg": "image",
    ".mp3": "audio",
    ".wav": "audio",
    ".ogg": "audio",
    ".m4a": "audio",
    ".mp4": "video",
    ".webm": "video",
    ".pdf": "document",
}


async def save_media_file(
    db: Database,
    file: UploadFile,
    title: str = "",
    category: str = "general",
    description: str = "",
    is_public_gallery: bool = True,
    uploaded_by: str = "admin",
) -> Dict[str, Any]:
    settings = get_settings()
    orig_name = file.filename or "upload.bin"
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_MEDIA_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"پسوند فایل ({ext}) مجاز نیست.",
        )

    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"حجم فایل نباید بیشتر از {settings.MAX_UPLOAD_MB} مگابایت باشد.",
        )

    media_type = ALLOWED_MEDIA_TYPES[ext]
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    sub_dir = settings.media_path / media_type
    sub_dir.mkdir(parents=True, exist_ok=True)
    target_path = sub_dir / stored_filename
    target_path.write_bytes(content)

    doc = {
        "id": new_id("med"),
        "title": (title or Path(orig_name).stem).strip(),
        "original_filename": orig_name,
        "stored_filename": stored_filename,
        "relative_path": f"{media_type}/{stored_filename}",
        "url": f"/media/{media_type}/{stored_filename}",
        "media_type": media_type,
        "mime_type": file.content_type or "application/octet-stream",
        "size_bytes": len(content),
        "category": category,
        "description": description.strip(),
        "is_public_gallery": is_public_gallery,
        "uploaded_by": uploaded_by,
        "created_at": utc_now().isoformat(),
    }
    db.media_files.insert_one(doc)
    doc.pop("_id", None)
    return doc


def delete_media_file(db: Database, media_id: str) -> None:
    doc = db.media_files.find_one({"id": media_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="فایل رسانه یافت نشد.")
    settings = get_settings()
    file_path = settings.media_path / doc["relative_path"]
    if file_path.exists() and file_path.is_file():
        file_path.unlink()
    db.media_files.delete_one({"id": media_id})


PUBLIC_ATTACHMENT_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
RECEIPT_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


async def save_public_upload_bytes(
    filename: str,
    raw_bytes: bytes,
    folder: str = "attachments",
    images_only: bool = False,
    max_mb: int = 10,
) -> Dict[str, Any]:
    """Persist public event attachments or card-transfer receipts onto the local server."""
    settings = get_settings()
    ext = Path(filename or "file.bin").suffix.lower()
    allowed = RECEIPT_IMAGE_EXTS if images_only else PUBLIC_ATTACHMENT_EXTS
    if ext not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"فرمت فایل ({ext}) مجاز نیست.",
        )
    if len(raw_bytes) > max_mb * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"حجم فایل نباید بیشتر از {max_mb} مگابایت باشد.",
        )

    stored_filename = f"{uuid.uuid4().hex}{ext}"
    sub_dir = settings.media_path / folder
    sub_dir.mkdir(parents=True, exist_ok=True)
    target_path = sub_dir / stored_filename
    target_path.write_bytes(raw_bytes)

    return {
        "original_filename": filename,
        "stored_filename": stored_filename,
        "url": f"/media/{folder}/{stored_filename}",
        "size_bytes": len(raw_bytes),
    }
