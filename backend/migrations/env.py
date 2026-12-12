"""Alembic environment.

The database URL comes from DATABASE_URL (environment or backend/.env), never from
alembic.ini. Tests pass their own URL and schema through `config.attributes`:
    cfg.attributes["url"] = ...; cfg.attributes["schema"] = "test_abc123"
or on the command line: `alembic -x schema=myschema upgrade head`.
"""

from alembic import context
from sqlalchemy import create_engine, text

from farmtwin.config import get_settings, to_psycopg_url
from farmtwin.db.tables import metadata

config = context.config
target_metadata = metadata


def _url() -> str:
    url = config.attributes.get("url")
    return to_psycopg_url(url) if url else get_settings().sqlalchemy_url()


def _schema() -> str | None:
    return config.attributes.get("schema") or context.get_x_argument(as_dictionary=True).get(
        "schema"
    )


def run_migrations_online() -> None:
    schema = _schema()
    engine = create_engine(_url(), connect_args={"options": "-c timezone=UTC"})
    with engine.connect() as connection:
        if schema:
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
            # Our tables go in `schema`; PostGIS types and functions live in public.
            connection.execute(text(f'SET search_path TO "{schema}", public'))
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema=schema,
            transaction_per_migration=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported; run against a database.")
run_migrations_online()
