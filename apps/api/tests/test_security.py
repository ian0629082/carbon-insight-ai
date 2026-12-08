import pytest
from fastapi.testclient import TestClient

from app import config
from app.config import _sqlalchemy_url
from app.main import app

client = TestClient(app)


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "test-key")


def test_requests_without_key_are_rejected_when_key_is_set(api_key):
    assert client.get("/api/v1/companies").status_code == 401
    assert client.get("/api/v1/companies", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/v1/companies", headers={"X-API-Key": "test-key"}).status_code == 200


def test_health_stays_public(api_key):
    assert client.get("/health").status_code == 200


def test_hosted_postgres_urls_use_psycopg_driver():
    url = "postgresql://u:p@ep-x.neon.tech/db?sslmode=require"
    assert _sqlalchemy_url(url) == "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require"
    assert _sqlalchemy_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert _sqlalchemy_url("sqlite:///x.db") == "sqlite:///x.db"
