"""Sections of a season plan (spec field-sections).

A section's current status is its latest non-retracted status event by happened_at,
ties broken by entered_at and then id (spec section-status).
"""

import uuid
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services import areas, quality, walks
from farmtwin.services.common import lock
from farmtwin.services.errors import ServiceError, id_conflict, not_found
from farmtwin.services.geo import GEOJSON_DIGITS, geojson, utm_srid_of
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


# --- geometry rules (design D1, D4) -------------------------------------------------


def check_geometry(
    conn: Connection,
    plan_id: uuid.UUID,
    farm_boundary_id: uuid.UUID,
    walk_id: uuid.UUID,
    section_id: uuid.UUID,
) -> None:
    """Refuse a section boundary (walk W's polygon) that sticks out of the plan's farm
    boundary, or overlaps another active section of the plan, by a region wider than
    the section tolerance. Work happens on UTM copies; nothing is changed or stored.

    A region is within tolerance when a negative buffer of half the tolerance leaves
    nothing: no point of it is more than tol/2 from its edge, so it is nowhere wider
    than tol. Areas in the errors are measured on the ellipsoid."""
    tol = quality.load_settings(conn).section_tolerance_m
    srid = utm_srid_of(
        conn, "SELECT geog FROM farm_boundary WHERE id = :fb", {"fb": farm_boundary_id}
    )
    params = {"w": walk_id, "fb": farm_boundary_id, "srid": srid, "half": tol / 2.0}
    outside = (
        conn.execute(
            text(
                """
                SELECT NOT ST_IsEmpty(ST_Buffer(o, -:half)) AS too_wide,
                       ST_Area(ST_Transform(o, 4326)::geography) AS area_m2
                FROM (
                    SELECT ST_CollectionExtract(ST_Difference(
                        ST_Transform(w.polygon::geometry, :srid),
                        ST_Transform(fb.geog::geometry, :srid)), 3) AS o
                    FROM walk w, farm_boundary fb WHERE w.id = :w AND fb.id = :fb
                ) x
                """
            ),
            params,
        )
        .mappings()
        .one()
    )
    if outside["too_wide"]:
        raise ServiceError(
            422,
            "section_outside_farm",
            f"The section reaches {outside['area_m2']:.1f} m2 outside the farm boundary, "
            f"in places wider than the {tol:g} m tolerance",
            area_outside_m2=round(outside["area_m2"], 2),
            tolerance_m=tol,
        )

    overlaps = conn.execute(
        text(
            """
            SELECT id, NOT ST_IsEmpty(ST_Buffer(o, -:half)) AS too_wide,
                   ST_Area(ST_Transform(o, 4326)::geography) AS area_m2
            FROM (
                SELECT s.id, ST_CollectionExtract(ST_Intersection(
                    ST_Transform(w.polygon::geometry, :srid),
                    ST_Transform(b.geog::geometry, :srid)), 3) AS o
                FROM walk w, section s
                JOIN section_boundary b ON b.id = s.current_boundary_id
                WHERE w.id = :w AND s.plan_id = :p AND s.removed_at IS NULL AND s.id <> :self
                  AND ST_Intersects(b.geog, w.polygon)
            ) x
            ORDER BY id
            """
        ),
        params | {"p": plan_id, "self": section_id},
    ).mappings()
    wide = [
        {"section_id": str(r["id"]), "overlap_m2": round(r["area_m2"], 2)}
        for r in overlaps
        if r["too_wide"]
    ]
    if wide:
        names = ", ".join(f"{o['section_id']} ({o['overlap_m2']:.1f} m2)" for o in wide)
        raise ServiceError(
            422,
            "section_overlap",
            f"The section overlaps {names}, in places wider than the {tol:g} m tolerance",
            overlaps=wide,
            tolerance_m=tol,
        )


# --- writes (design D5: idempotent by client id) -----------------------------------


def _check_attrs(name: Any, crop: Any, purpose: Any) -> tuple[str | None, str, str]:
    if purpose not in PURPOSES:
        raise ServiceError(
            422, "invalid_purpose", f"purpose must be one of {', '.join(PURPOSES)}; got {purpose!r}"
        )
    crop = crop.strip() if isinstance(crop, str) else ""
    if not crop:
        raise ServiceError(422, "invalid_crop", "crop must be a non-empty text")
    if name is not None and not isinstance(name, str):
        raise ServiceError(422, "invalid_name", "name must be text")
    name = name.strip() or None if name is not None else None
    return name, crop, purpose


def _plan_for_update(conn: Connection, plan_id: uuid.UUID):
    """Lock the plan: geometry checks and inserts of one plan run one at a time."""
    row = (
        conn.execute(
            text("SELECT id, farm_boundary_id FROM season_plan WHERE id = :p FOR UPDATE"),
            {"p": plan_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise not_found("plan", plan_id)
    return row


def _insert_boundary(
    conn: Connection, boundary_id: uuid.UUID, section_id: uuid.UUID, walk_id: uuid.UUID
) -> None:
    # The walk polygon, stored unchanged (spec field-sections).
    conn.execute(
        text(
            "INSERT INTO section_boundary (id, section_id, walk_id, geog, area_m2) "
            "SELECT :id, :s, w.id, w.polygon, w.area_m2 FROM walk w WHERE w.id = :w"
        ),
        {"id": boundary_id, "s": section_id, "w": walk_id},
    )


def add(
    conn: Connection,
    plan_id: uuid.UUID,
    section_id: uuid.UUID,
    name: Any,
    crop: Any,
    purpose: Any,
    walk_id: uuid.UUID,
) -> tuple[dict, bool]:
    name, crop, purpose = _check_attrs(name, crop, purpose)
    lock(conn, "section", section_id)
    bigha = quality.load_settings(conn).bigha_m2
    existing = (
        conn.execute(text(select_sections("s.id = :s")), {"s": section_id}).mappings().first()
    )
    if existing is not None:
        same = (
            existing["plan_id"] == plan_id
            and existing["name"] == name
            and existing["crop"] == crop
            and existing["purpose"] == purpose
            and existing["walk_id"] == walk_id
        )
        if not same:
            raise id_conflict("section", section_id)
        return section_json(existing, bigha), False

    plan = _plan_for_update(conn, plan_id)
    walks.finished_polygon(conn, walk_id)
    check_geometry(conn, plan_id, plan["farm_boundary_id"], walk_id, section_id)
    boundary_id = uuid.uuid5(section_id, str(walk_id))
    conn.execute(
        text(
            "INSERT INTO section (id, plan_id, name, crop, purpose, current_boundary_id) "
            "VALUES (:id, :p, :n, :c, :pu, :b)"
        ),
        {"id": section_id, "p": plan_id, "n": name, "c": crop, "pu": purpose, "b": boundary_id},
    )
    _insert_boundary(conn, boundary_id, section_id, walk_id)
    return section_json(get_row(conn, section_id), bigha), True


def get(conn: Connection, section_id: uuid.UUID) -> dict:
    return section_json(get_row(conn, section_id), quality.load_settings(conn).bigha_m2)


def patch(conn: Connection, section_id: uuid.UUID, changes: dict[str, Any]) -> dict:
    unknown = set(changes) - {"name", "crop", "purpose"}
    if unknown:
        raise ServiceError(422, "invalid_field", f"Cannot change: {', '.join(sorted(unknown))}")
    row = get_row(conn, section_id)
    name, crop, purpose = _check_attrs(
        changes.get("name", row["name"]),
        changes.get("crop", row["crop"]),
        changes.get("purpose", row["purpose"]),
    )
    conn.execute(
        text("UPDATE section SET name = :n, crop = :c, purpose = :pu WHERE id = :id"),
        {"n": name, "c": crop, "pu": purpose, "id": section_id},
    )
    return get(conn, section_id)


def replace_boundary(
    conn: Connection, section_id: uuid.UUID, boundary_id: uuid.UUID, walk_id: uuid.UUID
) -> tuple[dict, bool]:
    """Re-walk: a new boundary becomes current; earlier ones stay in the history."""
    lock(conn, "section-boundary", boundary_id)
    existing = conn.execute(
        text("SELECT section_id, walk_id FROM section_boundary WHERE id = :b"), {"b": boundary_id}
    ).first()
    if existing is not None:
        if (existing[0], existing[1]) != (section_id, walk_id):
            raise id_conflict("section_boundary", boundary_id)
        return get(conn, section_id), False
    row = get_row(conn, section_id)
    if row["removed_at"] is not None:
        raise ServiceError(409, "section_removed", f"Section {section_id} has been removed")
    plan = _plan_for_update(conn, row["plan_id"])
    walks.finished_polygon(conn, walk_id)
    check_geometry(conn, row["plan_id"], plan["farm_boundary_id"], walk_id, section_id)
    _insert_boundary(conn, boundary_id, section_id, walk_id)
    conn.execute(
        text("UPDATE section SET current_boundary_id = :b WHERE id = :s"),
        {"b": boundary_id, "s": section_id},
    )
    return get(conn, section_id), True


def remove(conn: Connection, section_id: uuid.UUID) -> dict:
    """Mark removed (once; repeating is harmless). Its land is free for new sections;
    the section, its boundaries and its events stay readable."""
    get_row(conn, section_id)
    conn.execute(
        text("UPDATE section SET removed_at = now() WHERE id = :s AND removed_at IS NULL"),
        {"s": section_id},
    )
    return get(conn, section_id)


def boundaries(conn: Connection, section_id: uuid.UUID) -> list[dict]:
    """Boundary history, newest first."""
    row = get_row(conn, section_id)
    bigha = quality.load_settings(conn).bigha_m2
    rows = conn.execute(
        text(
            "SELECT id, walk_id, area_m2, created_at, "
            f"ST_AsGeoJSON(geog, {GEOJSON_DIGITS}) AS polygon_json "
            "FROM section_boundary WHERE section_id = :s ORDER BY created_at DESC, id DESC"
        ),
        {"s": section_id},
    ).mappings()
    return [
        {
            "id": str(r["id"]),
            "walk_id": str(r["walk_id"]),
            "created_at": iso_z(r["created_at"]),
            "current": r["id"] == row["boundary_id"],
            "polygon": geojson(r["polygon_json"]),
            "area": areas.area(r["area_m2"], bigha),
        }
        for r in rows
    ]
