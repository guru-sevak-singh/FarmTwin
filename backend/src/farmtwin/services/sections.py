"""Sections of a season plan (spec field-sections): reading.

A section's current status is its latest non-retracted status event by happened_at,
ties broken by entered_at and then id (spec section-status).
"""

import uuid
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services import areas
from farmtwin.services.errors import not_found
from farmtwin.services.geo import GEOJSON_DIGITS, geojson
from farmtwin.services.ingest import iso_z

PURPOSES = ("cash_crop", "animal_fodder", "household_vegetables", "other")

# Latest non-retracted status event of section `s`.
CURRENT_STATUS_SQL = """
    SELECT e.id, e.status, e.happened_at FROM section_status_event e
    WHERE e.section_id = s.id AND e.kind = 'status'
      AND NOT EXISTS (SELECT 1 FROM section_status_event r WHERE r.retracts = e.id)
    ORDER BY e.happened_at DESC, e.entered_at DESC, e.id DESC
    LIMIT 1
"""


def select_sections(where: str) -> str:
    """Sections with their current boundary, the plan's farm boundary area and the
    current status. `where` is an SQL condition on `s` (section)."""
    return f"""
        SELECT s.id, s.plan_id, s.name, s.crop, s.purpose, s.removed_at, s.created_at,
               b.id AS boundary_id, b.walk_id, b.area_m2,
               ST_AsGeoJSON(b.geog, {GEOJSON_DIGITS}) AS polygon_json,
               fb.area_m2 AS farm_area_m2,
               cur.id AS status_event_id, cur.status, cur.happened_at AS status_at
        FROM section s
        JOIN section_boundary b ON b.id = s.current_boundary_id
        JOIN season_plan p ON p.id = s.plan_id
        JOIN farm_boundary fb ON fb.id = p.farm_boundary_id
        LEFT JOIN LATERAL ({CURRENT_STATUS_SQL}) cur ON true
        WHERE {where}
    """


def section_json(row, bigha_m2: float | None) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "plan_id": str(row["plan_id"]),
        "name": row["name"],
        "crop": row["crop"],
        "purpose": row["purpose"],
        "removed_at": iso_z(row["removed_at"]) if row["removed_at"] else None,
        "created_at": iso_z(row["created_at"]),
        "boundary": {
            "id": str(row["boundary_id"]),
            "walk_id": str(row["walk_id"]),
            "polygon": geojson(row["polygon_json"]),
        },
        "area": areas.area(row["area_m2"], bigha_m2),
        "share_of_farm_pct": areas.share_pct(row["area_m2"], row["farm_area_m2"]),
        "current_status": (
            {
                "status": row["status"],
                "happened_at": iso_z(row["status_at"]),
                "event_id": str(row["status_event_id"]),
            }
            if row["status"]
            else None
        ),
    }


def of_plan(conn: Connection, plan_id: uuid.UUID, bigha_m2: float | None) -> list[dict]:
    rows = conn.execute(
        text(select_sections("s.plan_id = :p") + " ORDER BY s.created_at, s.id"), {"p": plan_id}
    ).mappings()
    return [section_json(r, bigha_m2) for r in rows]


def get_row(conn: Connection, section_id: uuid.UUID):
    row = conn.execute(text(select_sections("s.id = :s")), {"s": section_id}).mappings().first()
    if row is None:
        raise not_found("section", section_id)
    return row
