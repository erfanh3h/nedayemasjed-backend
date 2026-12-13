"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Nedayemasjed API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Nedayemasjed API"
    APP_VERSION: str = "1.0.0"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    ENVIRONMENT: str = "development"

    MONGO_URI: str = "mongodb://localhost:27017/"
    MONGO_DB_NAME: str = "nedayemasjed_db"

    SECRET_KEY: str = "nedayemasjed-dev-secret-key-please-change-in-prod-32chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    USER_ACCESS_TOKEN_EXPIRE_MINUTES: int = 43200  # 30 days (1 month)
    ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours (1 day)
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14

    DEFAULT_ADMIN_USER: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "admin123456"

    MEDIA_DIR: str = "./media"
    BACKUP_DIR: str = "./Backups"
    MAX_UPLOAD_MB: int = 50

    PUBLIC_BASE_URL: str = "http://localhost:3000"
    CORS_ORIGINS: str = "*"

    @property
    def cors_origin_list(self) -> List[str]:
        raw = self.CORS_ORIGINS.strip()
        if not raw or raw == "*":
            return ["*"]
        return [item.strip() for item in raw.split(",") if item.strip()]

    @property
    def media_path(self) -> Path:
        path = Path(self.MEDIA_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def backup_path(self) -> Path:
        path = Path(self.BACKUP_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
