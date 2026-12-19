"""Configuration from environment variables (design D12).

Values come from the process environment, or from a `.env` file in the working directory.
"""

import re
from enum import StrEnum
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(StrEnum):
    DEV = "dev"
    TEST = "test"
    PRODUCTION = "production"


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
# An origin is scheme://host[:port], with no path, exactly as browsers send it.
_ORIGIN = re.compile(r"^https?://[a-z0-9.-]+(:[0-9]{1,5})?$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    env: Env = Field(default=Env.DEV, alias="FARMTWIN_ENV")
    admin_token_sha256: str | None = Field(default=None, alias="FARMTWIN_ADMIN_TOKEN_SHA256")
    test_database_url: str | None = Field(default=None, alias="FARMTWIN_TEST_DATABASE_URL")

    dashboard_origins_raw: str = Field(default="", alias="FARMTWIN_DASHBOARD_ORIGINS")

    @field_validator("database_url", "admin_token_sha256", "test_database_url", mode="before")
    @classmethod
    def _blank_is_unset(cls, v: object) -> object:
        # `KEY=` in a .env file means "not set", not an empty value
        return None if isinstance(v, str) and not v.strip() else v

    @property
    def dashboard_origins(self) -> list[str]:
        """Web addresses whose pages may read the API from a browser (CORS). Empty: none."""
        return [o.strip() for o in self.dashboard_origins_raw.split(",") if o.strip()]

    @model_validator(mode="after")
    def _check(self) -> Settings:
        for origin in self.dashboard_origins:
            if not _ORIGIN.match(origin):
                raise ConfigError(
                    f"FARMTWIN_DASHBOARD_ORIGINS: {origin!r} is not an exact web origin. Use "
                    "addresses like https://example.onrender.com (lower case, no path, no "
                    "final slash, no *), separated by commas"
                )
        if self.admin_token_sha256 is not None:
            self.admin_token_sha256 = self.admin_token_sha256.strip().lower()
            if not _SHA256_HEX.match(self.admin_token_sha256):
                raise ConfigError(
                    "FARMTWIN_ADMIN_TOKEN_SHA256 must be a 64-character hex SHA-256 hash. "
                    "Generate one with: uv run farmtwin-admin admin-token new"
                )
        if self.env is Env.PRODUCTION:
            missing = [
                name
                for name, value in (
                    ("DATABASE_URL", self.database_url),
                    ("FARMTWIN_ADMIN_TOKEN_SHA256", self.admin_token_sha256),
                )
                if not value
            ]
            if missing:
                raise ConfigError(f"Production mode requires these settings: {', '.join(missing)}")
        return self

    def sqlalchemy_url(self, url: str | None = None) -> str:
        """Return the database URL with the psycopg 3 driver selected."""
        url = url or self.database_url
        if not url:
            raise ConfigError("DATABASE_URL is not set (see backend/.env.example)")
        return to_psycopg_url(url)


def to_psycopg_url(url: str) -> str:
    """Neon gives `postgresql://` or `postgres://`; SQLAlchemy needs the driver named."""
    for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    raise ConfigError("Database URL must start with postgresql:// or postgres://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
