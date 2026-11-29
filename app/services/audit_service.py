"""Audit logging service for admin accountability."""

from typing import Any, Dict, Optional
from pymongo.database import Database

from app.core.security import utc_now
from app.schemas.common import new_id


def record_audit_log(
    db: Database,
    admin: Dict[str, Any],
    action: str,
    entity_type: str,
    entity_id: str = "",
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Persist an immutable audit log entry for an admin action."""
    db.audit_logs.insert_one(
        {
            "id": new_id("aud"),
            "admin_id": admin.get("id", ""),
            "admin_username": admin.get("username", "system"),
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "details": details or {},
            "created_at": utc_now().isoformat(),
        }
    )
