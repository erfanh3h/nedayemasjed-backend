"""Pytest fixtures using mongomock and temporary media directory."""

from pathlib import Path
import mongomock
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import mongo_manager
from app.core.seeder import seed_initial_data
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    get_settings.cache_clear()

    mock_client = mongomock.MongoClient()
    db = mongo_manager.connect(client=mock_client, db_name="nedayemasjed_test")
    seed_initial_data(db)

    with TestClient(app) as test_client:
        yield test_client

    mongo_manager.close()
    get_settings.cache_clear()
