"""Device registration, listing, revocation and token rotation (spec api-access)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from farmtwin.security import DEVICE_PREFIX, hash_token, hashes_match, new_token


class DeviceError(Exception):
    pass


@dataclass(frozen=True)
class Device:
    id: uuid.UUID
    name: str
    status: str
    created_at: datetime
    revoked_at: datetime | None


_COLUMNS = "id, name, status, created_at, revoked_at"


def register(conn: Connection, name: str) -> tuple[Device, str]:
    """Create a device; returns it with its token. The token is not stored."""
    name = name.strip()
    if not name:
        raise DeviceError("Device name must not be empty")
    if conn.execute(text("SELECT 1 FROM device WHERE name = :n"), {"n": name}).first():
        raise DeviceError(f"A device named {name!r} already exists")
    token = new_token(DEVICE_PREFIX)
    row = conn.execute(
        text(f"INSERT INTO device (name, token_sha256) VALUES (:n, :h) RETURNING {_COLUMNS}"),
        {"n": name, "h": hash_token(token)},
    ).one()
    return Device(*row), token


def list_all(conn: Connection) -> list[Device]:
    rows = conn.execute(text(f"SELECT {_COLUMNS} FROM device ORDER BY created_at, name"))
    return [Device(*r) for r in rows]


def find(conn: Connection, ref: str) -> Device:
    """Look a device up by ID or by exact name."""
    try:
        row = conn.execute(
            text(f"SELECT {_COLUMNS} FROM device WHERE id = :id"), {"id": uuid.UUID(ref)}
        ).first()
    except ValueError:
        row = conn.execute(
            text(f"SELECT {_COLUMNS} FROM device WHERE name = :n"), {"n": ref}
        ).first()
    if row is None:
        raise DeviceError(f"No device {ref!r}")
    return Device(*row)


def revoke(conn: Connection, ref: str) -> Device:
    dev = find(conn, ref)
    if dev.status == "revoked":
        raise DeviceError(f"Device {dev.name!r} is already revoked")
    row = conn.execute(
        text(
            "UPDATE device SET status = 'revoked', revoked_at = now(), "
            # A fresh random hash makes the old token unusable even if status were reset.
            "token_sha256 = :h WHERE id = :id RETURNING " + _COLUMNS
        ),
        {"id": dev.id, "h": hash_token(new_token(DEVICE_PREFIX))},
    ).one()
    return Device(*row)


def rotate(conn: Connection, ref: str) -> tuple[Device, str]:
    dev = find(conn, ref)
    if dev.status != "active":
        raise DeviceError(f"Device {dev.name!r} is revoked; register a new device instead")
    token = new_token(DEVICE_PREFIX)
    conn.execute(
        text("UPDATE device SET token_sha256 = :h WHERE id = :id"),
        {"id": dev.id, "h": hash_token(token)},
    )
    return dev, token


def authenticate(conn: Connection, token: str) -> Device | None:
    """The active device owning `token`, or None."""
    if not token.startswith(DEVICE_PREFIX):
        return None
    digest = hash_token(token)
    row = conn.execute(
        text(f"SELECT {_COLUMNS}, token_sha256 FROM device WHERE token_sha256 = :h"),
        {"h": digest},
    ).first()
    if row is None or not hashes_match(row.token_sha256, digest) or row.status != "active":
        return None
    return Device(*row[:5])
