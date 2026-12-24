from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app


def test_health():
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_hosted_database_urls_use_the_installed_driver():
    for given in ("postgres://u:p@h/db", "postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"):
        assert Settings(database_url=given).database_url == "postgresql+psycopg://u:p@h/db"


def test_readiness_checks_the_database(client):
    assert client.get("/health/ready").json() == {"status": "ready"}
