"""Which section(s) a GPS point was in (spec point-location, designs D11 and D12).

A plan is active at instant t when it is not archived, has a start date, and the
date of t in the farm's time zone is within [start_date, end_date] (open end allowed).
Each active plan's non-removed sections are matched by their *current* boundary.

Boundaries count as inside: a point within 1 cm of a polygon is in it. That covers
points on an edge (including an edge shared by two sections, which then returns
both), where floating-point rounding could otherwise put the point a hair outside.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services import farm
from farmtwin.services.errors import ServiceError, not_found
from farmtwin.services.ingest import iso_z

ON_BOUNDARY_M = 0.01


def locate(
    conn: Connection,
    *,
    point_id: uuid.UUID | None = None,
    lat: float | None = None,
    lon: float | None = None,
    at: datetime | None = None,
) -> dict[str, Any]:
    if point_id is not None:
        row = conn.execute(
            text("SELECT lat, lon, recorded_at FROM gps_point WHERE id = :id"), {"id": point_id}
        ).first()
        if row is None:
            raise not_found("point", point_id)
        lat, lon, at = row
    elif lat is None or lon is None or at is None:
        raise ServiceError(422, "invalid_query", "Give either point_id, or lat, lon and at")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ServiceError(422, "invalid_location", "lat or lon out of range")

    out: dict[str, Any] = {
        "point": {
            "id": str(point_id) if point_id else None,
            "lat": lat,
            "lon": lon,
            "at": iso_z(at),
        },
        "in_farm": False,
        "sections": [],
    }
    farm_row = farm.get_row(conn)
    if farm_row is None:
        return out
    params = {"lat": lat, "lon": lon, "at": at, "f": farm_row["id"], "eps": ON_BOUNDARY_M}
    point = "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography"
    out["in_farm"] = (
        conn.execute(
            text(
                f"SELECT COALESCE(ST_DWithin(geog, {point}, :eps), false) FROM farm_boundary "
                "WHERE farm_id = :f ORDER BY version DESC LIMIT 1"
            ),
            params,
        ).scalar()
        or False
    )
    rows = conn.execute(
        text(
            f"""
            SELECT p.id AS plan_id, p.name AS plan_name, s.id AS section_id,
                   s.name AS section_name, s.crop, s.purpose
            FROM season_plan p
            JOIN farm f ON f.id = p.farm_id
            JOIN section s ON s.plan_id = p.id AND s.removed_at IS NULL
            JOIN section_boundary b ON b.id = s.current_boundary_id
            WHERE p.farm_id = :f AND NOT p.archived AND p.start_date IS NOT NULL
              AND (CAST(:at AS timestamptz) AT TIME ZONE f.timezone)::date
                  BETWEEN p.start_date AND COALESCE(p.end_date, 'infinity'::date)
              AND ST_DWithin(b.geog, {point}, :eps)
            ORDER BY p.start_date, p.created_at, p.id, s.id
            """
        ),
        params,
    ).mappings()
    out["sections"] = [
        {
            "plan_id": str(r["plan_id"]),
            "plan_name": r["plan_name"],
            "section_id": str(r["section_id"]),
            "section_name": r["section_name"],
            "crop": r["crop"],
            "purpose": r["purpose"],
        }
        for r in rows
    ]
    return out
