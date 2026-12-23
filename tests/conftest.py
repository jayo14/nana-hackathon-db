import os

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.main import app
from app.models import Base

TEST_URL = os.environ.get(
    "NHI_TEST_DATABASE_URL", "postgresql+psycopg://nhi:nhi@localhost:5432/nhi_test"
)


@pytest.fixture(scope="session")
def engine():
    """A real Postgres built by the migrations, so tests exercise the shipped schema."""
    engine = create_engine(TEST_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    config = Config("alembic.ini")
    config.attributes["database_url"] = TEST_URL
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with Session(engine, expire_on_commit=False) as session:
        yield session
        session.rollback()
    with engine.begin() as conn:
        names = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {names} CASCADE"))


KEYS = {
    "reader": "k-reader",
    "researcher": "k-researcher",
    "reviewer": "k-reviewer",
    "admin": "k-admin",
}


@pytest.fixture
def client(db, engine):
    """API client whose requests each get their own committed transaction, as in production."""
    maker = sessionmaker(engine, expire_on_commit=False)

    def override_db():
        with maker() as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    settings = Settings(api_keys=",".join(f"{r}:{r}:{k}" for r, k in KEYS.items()))
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.clear()


class Api:
    def __init__(self, client: TestClient):
        self.client = client

    def call(self, method: str, path: str, role: str = "reviewer", **kw):
        return self.client.request(
            method, f"/api/v1{path}", headers={"X-API-Key": KEYS[role]}, **kw
        )

    def post(self, path: str, body: dict, role: str = "reviewer", expect: int | None = None):
        response = self.call("POST", path, role, json=body)
        assert response.status_code == (expect or response.status_code), response.text
        assert expect or response.is_success, response.text
        return response.json()

    def get(self, path: str, role: str = "reader", **params):
        response = self.call("GET", path, role, params=params)
        assert response.is_success, response.text
        return response.json()

    def source(self, url: str, authority: str = "official") -> str:
        return self.post("/sources", {"url": url, "authority": authority})["id"]


@pytest.fixture
def api(client) -> Api:
    return Api(client)
