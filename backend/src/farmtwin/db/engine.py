"""Database engine (synchronous SQLAlchemy + psycopg 3, design D2)."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine

from farmtwin.config import get_settings, to_psycopg_url


def make_engine(url: str, schema: str | None = None) -> Engine:
    """All sessions run in UTC. `schema` (used by tests) puts our tables first on the
    search path, with public after it for the PostGIS types and functions."""
    options = "-c timezone=UTC"
    if schema:
        options += f" -c search_path={schema},public"
    return create_engine(
        to_psycopg_url(url),
        pool_size=5,
        max_overflow=2,
        pool_pre_ping=True,  # Neon suspends idle computes; reconnect transparently
        pool_recycle=300,
        connect_args={"options": options},
    )


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return make_engine(settings.sqlalchemy_url())
