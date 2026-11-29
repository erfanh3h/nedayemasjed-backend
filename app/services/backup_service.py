"""Full database & media snapshot backup, listing, download, and restore service."""

import io
import json
from pathlib import Path
from typing import Any, Dict, List, Literal
import zipfile
from fastapi import HTTPException, status
from pymongo.database import Database

from app.core.config import get_settings
from app.core.security import utc_now

BACKUP_COLLECTIONS: List[str] = [
    "site_settings",
    "posts",
    "post_views",
    "events",
    "event_registrations",
    "campaigns",
    "payments",
    "media_files",
    "submissions",
    "users",
    "faqs",
    "mosque_figures",
    "youth_programs",
    "basij_programs",
    "program_enrollments",
    "hadiths",
    "devotional_texts",
    "zikr_stats",
    "khatm_state",
    "khatm_pledges",
    "audit_logs",
]


def build_backup_payload(db: Database, created_by: str = "system") -> Dict[str, Any]:
    """Export all website collections into a structured JSON-serializable payload."""
    payload: Dict[str, Any] = {
        "schema_version": "2.0",
        "exported_at": utc_now().isoformat(),
        "exported_by": created_by,
        "collections": {},
    }
    total_records = 0
    for col in BACKUP_COLLECTIONS:
        docs = list(db[col].find({}))
        for d in docs:
            d.pop("_id", None)
            if col == "users":
                d.pop("password_hash", None)
        payload["collections"][col] = docs
        total_records += len(docs)
    payload["total_records"] = total_records
    return payload


def build_zip_backup_bytes(db: Database, created_by: str = "system") -> tuple[bytes, int]:
    """Create a complete ZIP archive containing database.json and all local media files."""
    settings = get_settings()
    payload = build_backup_payload(db, created_by=created_by)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "database.json",
            json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
        )
        media_root = settings.media_path
        if media_root.exists():
            for path in media_root.rglob("*"):
                if path.is_file():
                    rel = path.relative_to(media_root).as_posix()
                    zf.write(path, arcname=f"media/{rel}")
    return buf.getvalue(), int(payload["total_records"])


def create_server_backup(
    db: Database,
    created_by: str,
    include_media: bool = False,
) -> Dict[str, Any]:
    """Persist a timestamped JSON or ZIP backup snapshot in BACKUP_DIR."""
    settings = get_settings()
    stamp = utc_now().strftime("%Y%m%d-%H%M%S")
    if include_media:
        filename = f"nedayemasjed-full-{stamp}.zip"
        raw_bytes, total_records = build_zip_backup_bytes(db, created_by=created_by)
    else:
        filename = f"nedayemasjed-db-{stamp}.json"
        payload = build_backup_payload(db, created_by=created_by)
        total_records = int(payload["total_records"])
        raw_bytes = json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")

    target = settings.backup_path / filename
    target.write_bytes(raw_bytes)
    return {
        "filename": filename,
        "format": "zip" if include_media else "json",
        "size_bytes": len(raw_bytes),
        "total_records": total_records,
        "collections_count": len(BACKUP_COLLECTIONS),
        "created_at": utc_now().isoformat(),
    }


def list_server_backups() -> List[Dict[str, Any]]:
    """List saved backup snapshots inside BACKUP_DIR sorted newest first."""
    settings = get_settings()
    items: List[Dict[str, Any]] = []
    if not settings.backup_path.exists():
        return items
    for p in settings.backup_path.iterdir():
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in (".json", ".zip"):
            continue
        stat = p.stat()
        from datetime import datetime, timezone

        mtime_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        items.append(
            {
                "filename": p.name,
                "format": "zip" if ext == ".zip" else "json",
                "size_bytes": stat.st_size,
                "created_at": mtime_iso,
            }
        )
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items


def resolve_backup_file(filename: str) -> Path:
    """Safely resolve a backup filename inside BACKUP_DIR."""
    clean_name = Path(filename).name
    if not clean_name or clean_name != filename or Path(clean_name).suffix.lower() not in (".json", ".zip"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="نام فایل بکاپ نامعتبر است.")
    settings = get_settings()
    target = (settings.backup_path / clean_name).resolve()
    if target.parent != settings.backup_path.resolve() or not target.exists() or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="فایل پشتیبان یافت نشد.")
    return target


def delete_server_backup(filename: str) -> None:
    target = resolve_backup_file(filename)
    target.unlink()


def restore_backup_payload(
    db: Database,
    payload: Dict[str, Any],
    mode: Literal["replace", "merge"] = "replace",
) -> Dict[str, Any]:
    """Restore collections from a parsed backup JSON payload (preserving admin accounts)."""
    collections = payload.get("collections")
    if not isinstance(collections, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ساختار فایل پشتیبان معتبر نیست.")

    restored_collections = 0
    restored_records = 0

    for col in BACKUP_COLLECTIONS:
        if col not in collections:
            continue
        docs = collections[col]
        if not isinstance(docs, list):
            continue

        clean_docs = []
        for d in docs:
            if isinstance(d, dict):
                item = dict(d)
                item.pop("_id", None)
                clean_docs.append(item)

        if mode == "replace":
            db[col].delete_many({})
            if clean_docs:
                db[col].insert_many(clean_docs)
            restored_records += len(clean_docs)
        else:
            key_field = "key" if col in ("site_settings", "zikr_stats", "khatm_state") else "id"
            for item in clean_docs:
                if key_field in item and item[key_field]:
                    db[col].update_one({key_field: item[key_field]}, {"$set": item}, upsert=True)
                else:
                    db[col].insert_one(item)
                restored_records += 1

        restored_collections += 1

    return {
        "restored_collections": restored_collections,
        "restored_records": restored_records,
        "mode": mode,
    }


def restore_backup_bytes(
    db: Database,
    raw_bytes: bytes,
    filename: str,
    mode: Literal["replace", "merge"] = "replace",
) -> Dict[str, Any]:
    """Restore from uploaded or saved .json or .zip backup bytes."""
    ext = Path(filename or "backup.json").suffix.lower()
    restored_media_files = 0

    if ext == ".zip":
        settings = get_settings()
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r") as zf:
                if "database.json" not in zf.namelist():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="فایل database.json در آرشیو بکاپ یافت نشد.",
                    )
                payload = json.loads(zf.read("database.json").decode("utf-8"))
                result = restore_backup_payload(db, payload, mode=mode)

                media_root = settings.media_path.resolve()
                for member in zf.infolist():
                    if member.is_dir() or not member.filename.startswith("media/"):
                        continue
                    rel_part = member.filename[len("media/") :]
                    if not rel_part or ".." in Path(rel_part).parts:
                        continue
                    dest = (media_root / rel_part).resolve()
                    if not str(dest).startswith(str(media_root)):
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(member.filename))
                    restored_media_files += 1

                result["restored_media_files"] = restored_media_files
                return result
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"خطا در خواندن فایل ZIP پشتیبان: {exc}",
            ) from exc

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"فایل JSON پشتیبان معتبر نیست: {exc}",
        ) from exc

    result = restore_backup_payload(db, payload, mode=mode)
    result["restored_media_files"] = 0
    return result
