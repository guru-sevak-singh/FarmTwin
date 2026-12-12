import pytest

from farmtwin.config import ConfigError, Settings, to_psycopg_url

HASH = "a" * 64


def make(**env: str) -> Settings:
    # _env_file=None: ignore any real backend/.env during tests
    return Settings(_env_file=None, **env)


def test_production_without_admin_token_hash_fails():
    with pytest.raises(ConfigError, match="FARMTWIN_ADMIN_TOKEN_SHA256"):
        make(FARMTWIN_ENV="production", DATABASE_URL="postgresql://u:p@h/db")


def test_production_without_database_url_fails():
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        make(FARMTWIN_ENV="production", FARMTWIN_ADMIN_TOKEN_SHA256=HASH)


def test_production_with_everything_starts():
    s = make(
        FARMTWIN_ENV="production",
        DATABASE_URL="postgresql://u:p@h/db",
        FARMTWIN_ADMIN_TOKEN_SHA256=HASH.upper(),
    )
    assert s.admin_token_sha256 == HASH


def test_dev_mode_allows_missing_values():
    assert make(FARMTWIN_ENV="dev").admin_token_sha256 is None


def test_bad_hash_rejected():
    with pytest.raises(ConfigError, match="64-character"):
        make(FARMTWIN_ADMIN_TOKEN_SHA256="not-a-hash")


@pytest.mark.parametrize("prefix", ["postgresql://", "postgres://", "postgresql+psycopg://"])
def test_psycopg_url(prefix):
    assert to_psycopg_url(prefix + "u:p@h/db?sslmode=require") == (
        "postgresql+psycopg://u:p@h/db?sslmode=require"
    )


def test_blank_values_mean_unset():
    s = make(FARMTWIN_ADMIN_TOKEN_SHA256="", DATABASE_URL="  ")
    assert s.admin_token_sha256 is None and s.database_url is None


def test_blank_admin_hash_still_fails_in_production():
    with pytest.raises(ConfigError, match="FARMTWIN_ADMIN_TOKEN_SHA256"):
        make(
            FARMTWIN_ENV="production",
            DATABASE_URL="postgresql://u:p@h/db",
            FARMTWIN_ADMIN_TOKEN_SHA256="",
        )
