"""MongoDB connection manager, collection accessors, and index initialization."""

from typing import Optional
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

from app.core.config import get_settings


class MongoManager:
    """Singleton-style MongoDB client and database wrapper."""

    def __init__(self) -> None:
        self._client: Optional[MongoClient] = None
        self._db: Optional[Database] = None

    def connect(self, client: Optional[MongoClient] = None, db_name: Optional[str] = None) -> Database:
        """Connect to MongoDB (or bind an injected client for testing)."""
        settings = get_settings()
        if client is not None:
            self._client = client
            self._db = client[db_name or settings.MONGO_DB_NAME]
        elif self._client is None:
            self._client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=5000)
            self._db = self._client[db_name or settings.MONGO_DB_NAME]
        assert self._db is not None
        self.ensure_indexes()
        return self._db

    @property
    def db(self) -> Database:
        if self._db is None:
            return self.connect()
        return self._db

    def ensure_indexes(self) -> None:
        """Create required unique, query, and TTL indexes (replacing Redis)."""
        db = self._db
        if db is None:
            return

        db.users.create_index([("mobile", ASCENDING)], unique=True)
        db.admins.create_index([("username", ASCENDING)], unique=True)
        db.site_settings.create_index([("key", ASCENDING)], unique=True)
        db.posts.create_index([("slug", ASCENDING)], unique=True)
        db.posts.create_index([("is_published", ASCENDING), ("is_pinned", DESCENDING), ("created_at", DESCENDING)])
        db.posts.create_index([("tags", ASCENDING)])
        db.events.create_index([("slug", ASCENDING)], unique=True)
        db.events.create_index([("status", ASCENDING), ("start_at", ASCENDING)])
        db.events.create_index([("tags", ASCENDING)])
        db.event_registrations.create_index([("tracking_code", ASCENDING)], unique=True)
        db.event_registrations.create_index([("event_id", ASCENDING), ("created_at", DESCENDING)])
        db.event_poll_votes.create_index([("event_id", ASCENDING), ("voter_key", ASCENDING)], unique=True)
        db.event_poll_votes.create_index([("event_id", ASCENDING), ("created_at", DESCENDING)])
        db.campaigns.create_index([("slug", ASCENDING)], unique=True)
        db.campaigns.create_index([("tags", ASCENDING)])
        db.payments.create_index([("authority", ASCENDING)], unique=True)
        db.payments.create_index([("tracking_code", ASCENDING)], unique=True)
        db.payments.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
        db.media_files.create_index([("created_at", DESCENDING)])
        db.media_files.create_index([("tags", ASCENDING)])
        db.youth_programs.create_index([("tags", ASCENDING)])
        db.basij_programs.create_index([("tags", ASCENDING)])
        db.faqs.create_index([("tags", ASCENDING)])
        db.submissions.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
        db.audit_logs.create_index([("created_at", DESCENDING)])

        # MongoDB TTL indexes replace Redis for OTP codes and rate limiting
        db.otp_codes.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
        db.otp_codes.create_index([("mobile", ASCENDING)])
        db.rate_limits.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)

    def ping(self) -> bool:
        try:
            self.db.command("ping")
            return True
        except Exception:
            return False

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._db = None


mongo_manager = MongoManager()


def get_db() -> Database:
    """FastAPI dependency returning active MongoDB database."""
    return mongo_manager.db
