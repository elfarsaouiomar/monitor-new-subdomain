import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from src.api.main import app
from src.core.config import settings
from src.services.monitoring_service import monitoring_service

TEST_DB_NAME = "monitoring_test"


@pytest.fixture(scope="function")
def test_db():
    client = MongoClient(
        f"mongodb://{settings.DB_HOST}:{settings.DB_PORT}",
        serverSelectionTimeoutMS=3000,
    )
    client.admin.command("ping")

    db = client[TEST_DB_NAME]
    db[settings.COLLECTION_NAME].delete_many({})

    yield db

    db[settings.COLLECTION_NAME].delete_many({})
    client.close()


@pytest.fixture(scope="function")
def client(test_db, monkeypatch):
    # The app connects to settings.DB_NAME on startup: point it at the test
    # database so tests never touch real data.
    monkeypatch.setattr(settings, "DB_NAME", TEST_DB_NAME)

    # No real network calls to discovery sources during API tests.
    async def fake_discover(domain):
        return {f"www.{domain}", f"api.{domain}"}

    monkeypatch.setattr(monitoring_service, "discover_subdomains", fake_discover)

    with TestClient(app) as c:
        yield c
