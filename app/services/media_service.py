"""Local filesystem media upload, validation, compression, and management on the same server."""

import io
import logging
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps
from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import utc_now
from app.schemas.common import new_id
from app.services.tag_service import normalize_tags

logger = logging.getLogger(__name__)

ALLOWED_MEDIA_TYPES = {
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".gif": "image",
    ".svg": "image",
    ".bmp": "image",
    ".avif": "image",
    ".mp3": "audio",
    ".wav": "audio",
    ".ogg": "audio",
    ".m4a": "audio",
    ".aac": "audio",
    ".flac": "audio",
    ".opus": "audio",
    ".amr": "audio",
    ".wma": "audio",
    ".mp4": "video",
    ".webm": "video",
    ".mkv": "video",
    ".mov": "video",
    ".avi": "video",
    ".3gp": "video",
    ".pdf": "document",
    ".doc": "document",
    ".docx": "document",
    ".xls": "document",
    ".xlsx": "document",
    ".ppt": "document",
    ".pptx": "document",
    ".txt": "document",
    ".csv": "document",
    ".rtf": "document",
    ".odt": "document",
    ".ods": "document",
    ".odp": "document",
}

BLOCKED_EXECUTABLE_EXTS = {
    ".exe",
    ".bat",
    ".cmd",
    ".sh",
    ".ps1",
    ".msi",
    ".vbs",
    ".js",
    ".mjs",
    ".cjs",
    ".com",
    ".scr",
    ".pif",
    ".jar",
    ".html",
    ".htm",
    ".php",
    ".asp",
    ".aspx",
    ".jsp",
}

MAX_IMAGE_DIMENSION = 2048
IMAGE_QUALITY_JPEG = 85
IMAGE_QUALITY_WEBP = 85


def compress_image_bytes(
    content: bytes,
    ext: str,
    mime_type: str,
) -> Tuple[bytes, str, str, bool]:
    """
    Compress raster images while preserving crisp visual quality.
    - Leaves SVG and animated GIFs untouched.
    - Resizes oversized images proportionally so longest edge <= 2048px.
    - Encodes JPEG/WEBP at high quality (85) with progressive/optimize flags.
    - Optimizes PNG losslessly; converts large opaque PNGs (>300KB) to WebP only when >=25% smaller.
    - Never returns a larger payload than the original and gracefully falls back on unreadable bytes.
    """
    ext_lower = ext.lower()
    if ext_lower in {".svg", ".avif"}:
        return content, ext_lower, mime_type, False

    try:
        with Image.open(io.BytesIO(content)) as img:
            # Skip animated GIFs / animated WebPs to preserve animation frames
            if getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1:
                return content, ext_lower, mime_type, False

            transposed = ImageOps.exif_transpose(img)
            w, h = transposed.size
            if max(w, h) > MAX_IMAGE_DIMENSION:
                transposed.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

            has_alpha = (
                transposed.mode in ("RGBA", "LA")
                or (transposed.mode == "P" and "transparency" in transposed.info)
            )

            if ext_lower in {".jpg", ".jpeg"}:
                rgb_img = transposed.convert("RGB")
                buf = io.BytesIO()
                rgb_img.save(
                    buf,
                    format="JPEG",
                    quality=IMAGE_QUALITY_JPEG,
                    optimize=True,
                    progressive=True,
                    subsampling="4:2:0",
                )
                candidate = buf.getvalue()
                if len(candidate) < len(content):
                    return candidate, ".jpg", "image/jpeg", True
                return content, ext_lower, mime_type, False

            if ext_lower == ".webp":
                target_img = transposed if has_alpha else transposed.convert("RGB")
                buf = io.BytesIO()
                target_img.save(buf, format="WEBP", quality=IMAGE_QUALITY_WEBP, method=6)
                candidate = buf.getvalue()
                if len(candidate) < len(content):
                    return candidate, ".webp", "image/webp", True
                return content, ext_lower, mime_type, False

            if ext_lower == ".png":
                png_buf = io.BytesIO()
                save_img = transposed
                if save_img.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                    save_img = save_img.convert("RGBA" if has_alpha else "RGB")
                save_img.save(png_buf, format="PNG", optimize=True, compress_level=9)
                png_bytes = png_buf.getvalue()

                # For large opaque PNGs (e.g. camera photos saved as PNG), WebP quality 86 preserves quality at a fraction of size
                if not has_alpha and len(png_bytes) > 300 * 1024:
                    webp_buf = io.BytesIO()
                    transposed.convert("RGB").save(webp_buf, format="WEBP", quality=86, method=6)
                    webp_bytes = webp_buf.getvalue()
                    if len(webp_bytes) <= len(png_bytes) * 0.75 and len(webp_bytes) < len(content):
                        return webp_bytes, ".webp", "image/webp", True

                if len(png_bytes) < len(content):
                    return png_bytes, ".png", "image/png", True
                return content, ext_lower, mime_type, False

            if ext_lower == ".bmp":
                buf = io.BytesIO()
                transposed.convert("RGB").save(buf, format="WEBP", quality=IMAGE_QUALITY_WEBP, method=6)
                candidate = buf.getvalue()
                if len(candidate) < len(content):
                    return candidate, ".webp", "image/webp", True
                return content, ext_lower, mime_type, False

    except Exception as exc:
        logger.debug("Image compression skipped for %s: %s", ext_lower, exc)

    return content, ext_lower, mime_type, False


def compress_audio_bytes(
    content: bytes,
    ext: str,
    mime_type: str,
) -> Tuple[bytes, str, str, bool, str]:
    """
    Compress voice/audio uploads when ffmpeg is available on the server.
    Transcodes uncompressed or high-bitrate audio into 96kbps MP3 for universal playback
    (including iOS/Android/desktop browsers) only if the result is smaller than original.
    """
    ext_lower = ext.lower()
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return content, ext_lower, mime_type, False, "skipped_no_ffmpeg"

    if len(content) < 64 * 1024:
        return content, ext_lower, mime_type, False, "skipped_small"

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            src_path = Path(tmpdir) / f"input{ext_lower or '.bin'}"
            dst_path = Path(tmpdir) / "output.mp3"
            src_path.write_bytes(content)

            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-i",
                    str(src_path),
                    "-vn",
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "96k",
                    "-ar",
                    "44100",
                    str(dst_path),
                ],
                capture_output=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and dst_path.exists():
                compressed = dst_path.read_bytes()
                if 0 < len(compressed) < len(content):
                    return compressed, ".mp3", "audio/mpeg", True, "compressed_mp3_96k"
                return content, ext_lower, mime_type, False, "kept_original_smaller"
            return content, ext_lower, mime_type, False, "ffmpeg_failed"
    except Exception as exc:
        logger.debug("Audio compression skipped for %s: %s", ext_lower, exc)
        return content, ext_lower, mime_type, False, "error_fallback"


def classify_media_type(ext: str, content_type: str = "", allow_any_file: bool = False) -> str:
    ext_lower = ext.lower()
    if ext_lower in ALLOWED_MEDIA_TYPES:
        return ALLOWED_MEDIA_TYPES[ext_lower]
    if allow_any_file:
        ct = (content_type or "").lower()
        if ct.startswith("image/"):
            return "image"
        if ct.startswith("audio/"):
            return "audio"
        if ct.startswith("video/"):
            return "video"
        return "file"
    return ""


async def save_media_file(
    db: Database,
    file: UploadFile,
    title: str = "",
    category: str = "general",
    description: str = "",
    is_public_gallery: bool = True,
    uploaded_by: str = "admin",
    allow_any_file: bool = False,
    tags: Optional[List[str]] = None,
) -> Dict[str, Any]:
    settings = get_settings()
    orig_name = file.filename or "upload.bin"
    ext = Path(orig_name).suffix.lower()

    if ext in BLOCKED_EXECUTABLE_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"پسوند فایل ({ext}) به دلایل امنیتی مجاز نیست.",
        )

    media_type = classify_media_type(ext, file.content_type or "", allow_any_file=allow_any_file)
    if not media_type:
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

    original_size_bytes = len(content)
    mime_type = file.content_type or "application/octet-stream"
    compressed = False
    compression_note = "none"

    if media_type == "image":
        content, ext, mime_type, compressed = compress_image_bytes(content, ext, mime_type)
        if compressed:
            compression_note = "image_optimized"
    elif media_type == "audio":
        content, ext, mime_type, compressed, compression_note = compress_audio_bytes(content, ext, mime_type)

    safe_ext = ext if ext else ".bin"
    stored_filename = f"{uuid.uuid4().hex}{safe_ext}"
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
        "mime_type": mime_type,
        "size_bytes": len(content),
        "original_size_bytes": original_size_bytes,
        "compressed": compressed,
        "compression_note": compression_note,
        "category": category,
        "description": description.strip(),
        "tags": normalize_tags(tags or []),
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

    if ext in RECEIPT_IMAGE_EXTS:
        raw_bytes, ext, _, _ = compress_image_bytes(raw_bytes, ext, "image/jpeg")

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
