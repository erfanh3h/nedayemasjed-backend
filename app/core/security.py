"""Password hashing, JWT token handling, and FastAPI auth dependencies."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pymongo.database import Database

from app.core.config import get_settings
from app.core.database import get_db
from app.core.permissions import admin_has_permission, resolve_admin_permissions

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)


def utc_now() -> datetime:
    """Return timezone-naive UTC datetime compatible with MongoDB & mongomock."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        return False
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(
    subject: str,
    actor_type: str,
    role: str = "member",
    extra: Optional[Dict[str, Any]] = None,
    expires_minutes: Optional[int] = None,
) -> str:
    settings = get_settings()
    if expires_minutes is None:
        expires_minutes = (
            settings.ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES
            if actor_type == "admin"
            else settings.USER_ACCESS_TOKEN_EXPIRE_MINUTES
        )
    expire = utc_now() + timedelta(minutes=expires_minutes)
    payload: Dict[str, Any] = {
        "sub": subject,
        "actor_type": actor_type,
        "role": role,
        "exp": expire,
        "type": "access",
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="نشست کاربری نامعتبر یا منقضی شده است.",
        ) from exc


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Database = Depends(get_db),
) -> Optional[Dict[str, Any]]:
    """Return authenticated public user if a valid user token is provided, else None."""
    if not credentials:
        return None
    payload = decode_token(credentials.credentials)
    if payload.get("actor_type") != "user":
        return None
    user_id = payload.get("sub")
    user = db.users.find_one({"id": user_id})
    if not user or not user.get("is_active", True):
        return None
    user.pop("_id", None)
    user.pop("password_hash", None)
    return user


def get_current_user(user: Optional[Dict[str, Any]] = Depends(get_optional_user)) -> Dict[str, Any]:
    """Require an authenticated public user."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="برای انجام این عملیات باید وارد حساب کاربری خود شوید.",
        )
    return user


def get_current_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Database = Depends(get_db),
) -> Dict[str, Any]:
    """Require an authenticated admin user."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="احراز هویت مدیر الزامی است.",
        )
    payload = decode_token(credentials.credentials)
    if payload.get("actor_type") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="دسترسی مدیریتی وجود ندارد.",
        )
    admin = db.admins.find_one({"id": payload.get("sub")})
    if not admin or not admin.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="حساب مدیر یافت نشد یا غیرفعال است.",
        )
    admin.pop("_id", None)
    admin.pop("password_hash", None)
    admin["permissions"] = resolve_admin_permissions(admin)
    return admin


def require_admin_roles(*allowed_roles: str):
    """Dependency factory enforcing specific admin RBAC roles."""

    def _checker(admin: Dict[str, Any] = Depends(get_current_admin)) -> Dict[str, Any]:
        if admin.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="سطح دسترسی شما برای این بخش کافی نیست.",
            )
        return admin

    return _checker


def require_permission(permission: str):
    """Dependency factory enforcing granular permission key on admin routes."""

    def _checker(admin: Dict[str, Any] = Depends(get_current_admin)) -> Dict[str, Any]:
        if not admin_has_permission(admin, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"مجوز لازم ({permission}) در سطح دسترسی شما تعریف نشده است.",
            )
        return admin

    return _checker


def require_any_permission(*permissions: str):
    """Dependency factory allowing an admin who holds at least one of the listed permission keys."""

    def _checker(admin: Dict[str, Any] = Depends(get_current_admin)) -> Dict[str, Any]:
        if not any(admin_has_permission(admin, perm) for perm in permissions):
            joined = " یا ".join(permissions)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"حداقل یکی از مجوزهای لازم ({joined}) در سطح دسترسی شما تعریف نشده است.",
            )
        return admin

    return _checker
