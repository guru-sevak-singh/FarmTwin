"""Shared fixtures. Database tests run in a throwaway schema on the Neon `test`
branch (FARMTWIN_TEST_DATABASE_URL), created and migrated once per test session and
dropped at the end (design D13). They are skipped if that URL is not set.

Raw GPS points cannot be deleted (by design), so tests never clean up between
each other: every test creates its own devices/machines and only looks at those.
"""

import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from farmtwin.config import Settings
from farmtwin.db.engine import make_engine

BACKEND_DIR = __import__("pathlib").Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def db_url() -> str:
    url = Settings().test_database_url
    if not url:
        pytest.skip("FARMTWIN_TEST_DATABASE_URL is not set (see backend/.env.example)")
    if url == Settings().database_url:
        pytest.exit("FARMTWIN_TEST_DATABASE_URL must not be the same as DATABASE_URL", 2)
    return url


@pytest.fixture(scope="session")
def db_schema(db_url: str):
    schema = "test_" + uuid.uuid4().hex[:12]
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["url"] = db_url
    cfg.attributes["schema"] = schema
    command.upgrade(cfg, "head")
    yield schema
    cleanup = make_engine(db_url)
    with cleanup.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
    cleanup.dispose()


@pytest.fixture(scope="session")
def engine(db_url: str, db_schema: str) -> Engine:
    eng = make_engine(db_url, schema=db_schema)
    yield eng
    eng.dispose()


# --- API fixtures ------------------------------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from farmtwin.api.main import create_app  # noqa: E402
from farmtwin.security import ADMIN_PREFIX, hash_token, new_token  # noqa: E402
from farmtwin.services import devices as device_service  # noqa: E402

ADMIN_TOKEN = new_token(ADMIN_PREFIX)


@pytest.fixture(scope="session")
def app_settings() -> Settings:
    return Settings(
        _env_file=None, FARMTWIN_ENV="test", FARMTWIN_ADMIN_TOKEN_SHA256=hash_token(ADMIN_TOKEN)
    )


@pytest.fixture
def app(engine, app_settings):
    return create_app(settings=app_settings, engine=engine, listen_for_notifications=False)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_headers() -> dict:
    return {"Authorization": f"Bearer {ADMIN_TOKEN}"}


@pytest.fixture
def new_device(engine):
    """Factory: registers a fresh device; returns (Device, token)."""

    def make(name: str | None = None):
        with engine.begin() as conn:
            return device_service.register(conn, name or f"dev-{uuid.uuid4().hex[:10]}")

    return make
