"""The farm and its boundary versions (spec farm-boundary).

There is one farm. The schema allows more later; until then the API always works
on the oldest farm row. Boundary versions are append-only (a trigger enforces it).
"""

import uuid
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services import areas, walks
from farmtwin.services.common import lock
from farmtwin.services.errors import ServiceError, id_conflict
from farmtwin.services.geo import GEOJSON_DIGITS, geojson
from farmtwin.services.ingest import iso_z
from farmtwin.services.quality import load_settings

DEFAULT_TIMEZONE = "Asia/Kolkata"


def get_row(conn: Connection, for_update: bool = False):
    sql = "SELECT id, name, timezone, created_at FROM farm ORDER BY created_at, id LIMIT 1"
    return conn.execute(text(sql + (" FOR UPDATE" if for_update else ""))).mappings().first()


def _check_timezone(conn: Connection, tz: str) -> None:
    # PostgreSQL's own time zone list: the same zones it uses for plan dates (D11).
    ok = conn.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = :tz)"), {"tz": tz}
    ).scalar_one()
    if not ok:
        raise ServiceError(422, "invalid_timezone", f"Unknown time zone {tz!r}")


def put(conn: Connection, name: str, timezone: str | None) -> dict[str, Any]:
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        raise ServiceError(422, "invalid_name", "The farm needs a name")
    if timezone is not None:
        _check_timezone(conn, timezone)
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('farmtwin-farm', 0))"))
    row = get_row(conn, for_update=True)
    if row is None:
        conn.execute(
            text("INSERT INTO farm (name, timezone) VALUES (:n, :tz)"),
            {"n": name, "tz": timezone or DEFAULT_TIMEZONE},
        )
    else:
        conn.execute(
            text("UPDATE farm SET name = :n, timezone = COALESCE(:tz, timezone) WHERE id = :id"),
            {"n": name, "tz": timezone, "id": row["id"]},
        )
    return get(conn)


def require(conn: Connection, for_update: bool = False):
    row = get_row(conn, for_update)
    if row is None:
        raise ServiceError(409, "no_farm", "Create the farm first (PUT /api/farm)")
    return row


_BOUNDARY_COLS = (
    "b.id, b.farm_id, b.version, b.walk_id, b.area_m2, b.created_at, "
    f"ST_AsGeoJSON(b.geog, {GEOJSON_DIGITS}) AS polygon_json"
)


def boundary_json(row, bigha_m2: float | None) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "version": row["version"],
        "created_at": iso_z(row["created_at"]),
        "walk_id": str(row["walk_id"]),
        "polygon": geojson(row["polygon_json"]),
        "area": areas.area(row["area_m2"], bigha_m2),
    }


def current_boundary(conn: Connection, farm_id: uuid.UUID):
    return (
        conn.execute(
            text(
                f"SELECT {_BOUNDARY_COLS} FROM farm_boundary b WHERE b.farm_id = :f "
                "ORDER BY b.version DESC LIMIT 1"
            ),
            {"f": farm_id},
        )
        .mappings()
        .first()
    )


def get(conn: Connection) -> dict[str, Any]:
    row = get_row(conn)
    if row is None:
        raise ServiceError(404, "farm_not_found", "The farm has not been created yet")
    current = current_boundary(conn, row["id"])
    bigha = load_settings(conn).bigha_m2
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "timezone": row["timezone"],
        "created_at": iso_z(row["created_at"]),
        "boundary": boundary_json(current, bigha) if current else None,
    }


def add_boundary(
    conn: Connection, boundary_id: uuid.UUID, walk_id: uuid.UUID
) -> tuple[dict[str, Any], bool]:
    """Add a new boundary version from a finished walk. Returns (version, created)."""
    bigha = load_settings(conn).bigha_m2
    lock(conn, "farm-boundary", boundary_id)
    existing = (
        conn.execute(
            text(f"SELECT {_BOUNDARY_COLS} FROM farm_boundary b WHERE b.id = :id"),
            {"id": boundary_id},
        )
        .mappings()
        .first()
    )
    if existing is not None:
        if existing["walk_id"] != walk_id:
            raise id_conflict("farm_boundary", boundary_id)
        return boundary_json(existing, bigha), False

    farm = require(conn, for_update=True)  # also serialises version numbers
    walks.finished_polygon(conn, walk_id)
    conn.execute(
        text(
            "INSERT INTO farm_boundary (id, farm_id, version, walk_id, geog, area_m2) "
            "SELECT :id, :f, COALESCE((SELECT max(version) FROM farm_boundary "
            "                          WHERE farm_id = :f), 0) + 1, "
            "       w.id, w.polygon, w.area_m2 FROM walk w WHERE w.id = :w"
        ),
        {"id": boundary_id, "f": farm["id"], "w": walk_id},
    )
    row = (
        conn.execute(
            text(f"SELECT {_BOUNDARY_COLS} FROM farm_boundary b WHERE b.id = :id"),
            {"id": boundary_id},
        )
        .mappings()
        .one()
    )
    return boundary_json(row, bigha), True


def list_boundaries(conn: Connection) -> list[dict[str, Any]]:
    farm = get_row(conn)
    if farm is None:
        return []
    bigha = load_settings(conn).bigha_m2
    rows = conn.execute(
        text(
            f"SELECT {_BOUNDARY_COLS} FROM farm_boundary b WHERE b.farm_id = :f "
            "ORDER BY b.version DESC"
        ),
        {"f": farm["id"]},
    ).mappings()
    return [boundary_json(r, bigha) for r in rows]
