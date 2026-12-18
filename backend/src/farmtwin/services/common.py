"""Small helpers shared by the planning services."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services.errors import ServiceError


def lock(conn: Connection, kind: str, key: uuid.UUID) -> None:
    """Serialise writes for one client id until the transaction ends, so two copies
    of the same retried request can never both insert (design D5)."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"farmtwin-{kind}:{key}"},
    )


def parse_utc(value: Any, name: str) -> datetime:
    """An ISO-8601 date-time that must carry a UTC offset; returned in UTC."""
    if not isinstance(value, str):
        raise ServiceError(422, "invalid_time", f"{name} must be an ISO-8601 date-time string")
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        raise ServiceError(422, "invalid_time", f"{name} is not an ISO-8601 date-time") from None
    if dt.utcoffset() is None:
        raise ServiceError(422, "time_without_timezone", f"{name} needs a UTC offset, e.g. Z")
    return dt.astimezone(UTC)


def iso_date(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def uid(value: uuid.UUID | None) -> str | None:
    return str(value) if value is not None else None
