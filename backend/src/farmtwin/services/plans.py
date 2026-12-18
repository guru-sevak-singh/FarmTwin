"""Season plans (spec season-planning).

No calendar is built in: any number of plans per year and season, overlapping freely.
Plans are never deleted, only archived. Every create is idempotent by client id (D5).
"""

import re
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services import areas, farm, quality, sections
from farmtwin.services.common import iso_date, lock, uid
from farmtwin.services.errors import ServiceError, id_conflict, not_found
from farmtwin.services.ingest import iso_z

SEASON_TYPES = ("rabi", "kharif", "zaid", "other")
_YEAR = re.compile(r"^(\d{4})-(\d{2})$")


@dataclass(frozen=True)
class PlanFields:
    agricultural_year: str
    season_type: str
    name: str
    start_date: date | None
    end_date: date | None


def check_year(value: Any) -> str:
    m = _YEAR.match(value) if isinstance(value, str) else None
    if not m or int(m[2]) != (int(m[1]) + 1) % 100:
        raise ServiceError(
            422,
            "invalid_agricultural_year",
            f"agricultural_year must look like 2026-27 (YYYY-YY, YY = YYYY+1); got {value!r}",
        )
    return value


def check_fields(f: PlanFields) -> PlanFields:
    check_year(f.agricultural_year)
    if f.season_type not in SEASON_TYPES:
        raise ServiceError(
            422,
            "invalid_season_type",
            f"season_type must be one of {', '.join(SEASON_TYPES)}; got {f.season_type!r}",
        )
    name = f.name.strip() if isinstance(f.name, str) else ""
    if not name:
        raise ServiceError(422, "invalid_name", "A plan needs a name")
    if f.start_date and f.end_date and f.end_date < f.start_date:
        raise ServiceError(422, "invalid_dates", "end_date must be on or after start_date")
    return PlanFields(f.agricultural_year, f.season_type, name, f.start_date, f.end_date)


_PLAN_SQL = """
    SELECT p.*, fb.version AS farm_boundary_version
    FROM season_plan p JOIN farm_boundary fb ON fb.id = p.farm_boundary_id
"""


def _row(conn: Connection, plan_id: uuid.UUID):
    return conn.execute(text(_PLAN_SQL + " WHERE p.id = :id"), {"id": plan_id}).mappings().first()


def require_row(conn: Connection, plan_id: uuid.UUID):
    row = _row(conn, plan_id)
    if row is None:
        raise not_found("plan", plan_id)
    return row


def plan_json(row) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "farm_id": str(row["farm_id"]),
        "farm_boundary_id": str(row["farm_boundary_id"]),
        "farm_boundary_version": row["farm_boundary_version"],
        "agricultural_year": row["agricultural_year"],
        "season_type": row["season_type"],
        "name": row["name"],
        "start_date": iso_date(row["start_date"]),
        "end_date": iso_date(row["end_date"]),
        "archived": row["archived"],
        "created_at": iso_z(row["created_at"]),
        "source_plan_id": uid(row["source_plan_id"]),
    }


def _same(row, f: PlanFields, source_plan_id: uuid.UUID | None) -> bool:
    return (
        row["agricultural_year"] == f.agricultural_year
        and row["season_type"] == f.season_type
        and row["name"] == f.name
        and row["start_date"] == f.start_date
        and row["end_date"] == f.end_date
        and row["source_plan_id"] == source_plan_id
    )


def _insert(
    conn: Connection,
    plan_id: uuid.UUID,
    f: PlanFields,
    farm_id: uuid.UUID,
    farm_boundary_id: uuid.UUID,
    source_plan_id: uuid.UUID | None,
) -> None:
    conn.execute(
        text(
            "INSERT INTO season_plan (id, farm_id, farm_boundary_id, agricultural_year, "
            "season_type, name, start_date, end_date, source_plan_id) "
            "VALUES (:id, :farm, :fb, :y, :st, :n, :sd, :ed, :src)"
        ),
        {
            "id": plan_id,
            "farm": farm_id,
            "fb": farm_boundary_id,
            "y": f.agricultural_year,
            "st": f.season_type,
            "n": f.name,
            "sd": f.start_date,
            "ed": f.end_date,
            "src": source_plan_id,
        },
    )


def create(conn: Connection, plan_id: uuid.UUID, fields: PlanFields) -> tuple[dict, bool]:
    f = check_fields(fields)
    lock(conn, "plan", plan_id)
    existing = _row(conn, plan_id)
    if existing is not None:
        if not _same(existing, f, None):
            raise id_conflict("plan", plan_id)
        return plan_json(existing), False
    farm_row = farm.get_row(conn)
    boundary = farm.current_boundary(conn, farm_row["id"]) if farm_row else None
    if boundary is None:
        raise ServiceError(409, "no_farm_boundary", "Walk the farm boundary before creating a plan")
    _insert(conn, plan_id, f, farm_row["id"], boundary["id"], None)
    return plan_json(_row(conn, plan_id)), True


def copy(
    conn: Connection, source_id: uuid.UUID, plan_id: uuid.UUID, fields: PlanFields
) -> tuple[dict, bool]:
    """A new plan with a copy of each non-removed section of the source: boundary,
    name, crop and purpose, but no status events. Section ids are
    uuid5(new plan id, source section id), so a retried copy is identical (D6)."""
    f = check_fields(fields)
    lock(conn, "plan", plan_id)
    source = require_row(conn, source_id)
    existing = _row(conn, plan_id)
    if existing is not None:
        if not _same(existing, f, source_id):
            raise id_conflict("plan", plan_id)
        return plan_json(existing), False

    _insert(conn, plan_id, f, source["farm_id"], source["farm_boundary_id"], source_id)
    src_sections = conn.execute(
        text(
            "SELECT s.id, s.name, s.crop, s.purpose, b.id AS boundary_id "
            "FROM section s JOIN section_boundary b ON b.id = s.current_boundary_id "
            "WHERE s.plan_id = :p AND s.removed_at IS NULL ORDER BY s.created_at, s.id"
        ),
        {"p": source_id},
    ).mappings()
    for s in src_sections:
        sid = uuid.uuid5(plan_id, str(s["id"]))
        bid = uuid.uuid5(sid, str(s["boundary_id"]))
        conn.execute(
            text(
                "INSERT INTO section (id, plan_id, name, crop, purpose, current_boundary_id) "
                "VALUES (:id, :p, :n, :c, :pu, :b)"
            ),
            {"id": sid, "p": plan_id, "n": s["name"], "c": s["crop"], "pu": s["purpose"], "b": bid},
        )
        conn.execute(
            text(
                "INSERT INTO section_boundary (id, section_id, walk_id, geog, area_m2) "
                "SELECT :id, :s, walk_id, geog, area_m2 FROM section_boundary WHERE id = :src"
            ),
            {"id": bid, "s": sid, "src": s["boundary_id"]},
        )
    return plan_json(_row(conn, plan_id)), True


def list_plans(
    conn: Connection, agricultural_year: str | None, include_archived: bool
) -> list[dict]:
    conds, params = ["true"], {}
    if agricultural_year is not None:
        conds.append("p.agricultural_year = :y")
        params["y"] = agricultural_year
    if not include_archived:
        conds.append("NOT p.archived")
    rows = conn.execute(
        text(_PLAN_SQL + f" WHERE {' AND '.join(conds)} ORDER BY p.created_at DESC, p.id DESC"),
        params,
    ).mappings()
    return [plan_json(r) for r in rows]


def get(conn: Connection, plan_id: uuid.UUID) -> dict:
    row = require_row(conn, plan_id)
    settings = quality.load_settings(conn)
    out = plan_json(row)
    fb_area = conn.execute(
        text("SELECT area_m2 FROM farm_boundary WHERE id = :id"), {"id": row["farm_boundary_id"]}
    ).scalar_one()
    out["farm_area"] = areas.area(fb_area, settings.bigha_m2)
    out["sections"] = sections.of_plan(conn, plan_id, settings.bigha_m2)
    return out


PATCHABLE = ("name", "agricultural_year", "season_type", "start_date", "end_date", "archived")


def patch(conn: Connection, plan_id: uuid.UUID, changes: dict[str, Any]) -> dict:
    """Set the given fields to the given values (so applying a patch twice is the same
    as once). `archived` hides a plan from the default list; nothing is deleted."""
    unknown = set(changes) - set(PATCHABLE)
    if unknown:
        raise ServiceError(422, "invalid_field", f"Cannot change: {', '.join(sorted(unknown))}")
    row = (
        conn.execute(text("SELECT * FROM season_plan WHERE id = :id FOR UPDATE"), {"id": plan_id})
        .mappings()
        .first()
    )
    if row is None:
        raise not_found("plan", plan_id)
    merged = {k: changes.get(k, row[k]) for k in PATCHABLE}
    if not isinstance(merged["archived"], bool):
        raise ServiceError(422, "invalid_archived", "archived must be true or false")
    f = check_fields(
        PlanFields(
            merged["agricultural_year"],
            merged["season_type"],
            merged["name"],
            merged["start_date"],
            merged["end_date"],
        )
    )
    conn.execute(
        text(
            "UPDATE season_plan SET name = :n, agricultural_year = :y, season_type = :st, "
            "start_date = :sd, end_date = :ed, archived = :a WHERE id = :id"
        ),
        {
            "n": f.name,
            "y": f.agricultural_year,
            "st": f.season_type,
            "sd": f.start_date,
            "ed": f.end_date,
            "a": merged["archived"],
            "id": plan_id,
        },
    )
    return plan_json(_row(conn, plan_id))
