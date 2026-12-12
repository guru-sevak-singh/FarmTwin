"""Track history queries and the JSON shape of a point (spec track-history)."""

import base64
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, text

from farmtwin.services.ingest import iso_z

_FIELDS = (
    "altitude_m",
    "accuracy_m",
    "vertical_accuracy_m",
    "speed_mps",
    "bearing_deg",
    "battery_pct",
    "provider",
)


def select_points(where: str) -> str:
    """SELECT for points with their derived machine (assignment covering recorded_at)
    and current flags. `where` is an SQL condition on `p` (gps_point)."""
    return (
        "SELECT p.id, p.device_id, a.machine_id, p.recorded_at, p.received_at, p.lat, p.lon, "
        + ", ".join(f"p.{f}" for f in _FIELDS)
        + ", COALESCE(q.flags, '{}') AS flags "
        "FROM gps_point p "
        "LEFT JOIN point_quality q ON q.point_id = p.id "
        "LEFT JOIN assignment a ON a.device_id = p.device_id AND a.valid @> p.recorded_at "
        f"WHERE {where}"
    )


def point_json(row, flags: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "device_id": str(row["device_id"]),
        "machine_id": str(row["machine_id"]) if row["machine_id"] else None,
        "recorded_at": iso_z(row["recorded_at"]),
        "received_at": iso_z(row["received_at"]),
        "lat": row["lat"],
        "lon": row["lon"],
        **{f: row[f] for f in _FIELDS},
        "flags": sorted(row["flags"]) if flags is None else flags,
    }


# --- queries -----------------------------------------------------------------------


MAX_RANGE = timedelta(days=31)
DEFAULT_LIMIT = 10_000
MAX_LIMIT = 50_000


class CursorError(ValueError):
    pass


@dataclass(frozen=True)
class Cursor:
    """Position after the last returned point. `prev_t` lets segment_start continue
    correctly across pages."""

    t: datetime
    id: uuid.UUID

    def encode(self) -> str:
        raw = json.dumps({"t": self.t.isoformat(), "i": str(self.id)}).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, value: str) -> Cursor:
        try:
            data = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
            t = datetime.fromisoformat(data["t"])
            if t.utcoffset() is None:
                raise ValueError
            return cls(t, uuid.UUID(data["i"]))
        except ValueError, KeyError, TypeError, json.JSONDecodeError:
            raise CursorError("invalid cursor") from None


@dataclass(frozen=True)
class Page:
    points: list[dict]
    next_cursor: str | None


def track(
    conn: Connection,
    *,
    device_id: uuid.UUID | None,
    machine_id: uuid.UUID | None,
    start: datetime,
    end: datetime,
    clean: bool,
    limit: int,
    cursor: Cursor | None,
    segment_gap_s: float,
) -> Page:
    """Points in [start, end) for one device or machine, ordered by recorded_at, id."""
    conds = ["p.recorded_at >= :start", "p.recorded_at < :end"]
    params: dict = {"start": start, "end": end, "lim": limit + 1}
    if device_id is not None:
        conds.append("p.device_id = :dev")
        params["dev"] = device_id
    else:
        conds.append("a.machine_id = :mach")  # only while the device was on this machine
        params["mach"] = machine_id
    if clean:
        conds.append("COALESCE(q.flags, '{}') = '{}'")
    if cursor is not None:
        conds.append("(p.recorded_at, p.id) > (:ct, :ci)")
        params |= {"ct": cursor.t, "ci": cursor.id}
    rows = (
        conn.execute(
            text(select_points(" AND ".join(conds)) + " ORDER BY p.recorded_at, p.id LIMIT :lim"),
            params,
        )
        .mappings()
        .all()
    )

    more = len(rows) > limit
    rows = rows[:limit]
    out = []
    prev_t = cursor.t if cursor is not None else None
    for r in rows:
        item = point_json(r)
        gap = None if prev_t is None else (r["recorded_at"] - prev_t).total_seconds()
        item["segment_start"] = gap is None or gap > segment_gap_s
        out.append(item)
        prev_t = r["recorded_at"]
    next_cursor = Cursor(rows[-1]["recorded_at"], rows[-1]["id"]).encode() if more else None
    return Page(out, next_cursor)


def devices_overview(conn: Connection) -> list[dict]:
    rows = conn.execute(
        text(
            "SELECT d.id, d.name, d.status, a.machine_id, "
            "  (SELECT max(recorded_at) FROM gps_point WHERE device_id = d.id) AS last_recorded_at,"
            "  (SELECT max(received_at) FROM gps_point WHERE device_id = d.id) AS last_received_at "
            "FROM device d "
            "LEFT JOIN assignment a ON a.device_id = d.id AND a.valid @> now() "
            "ORDER BY d.name"
        )
    ).mappings()
    return [
        {
            "id": str(r["id"]),
            "name": r["name"],
            "status": r["status"],
            "current_machine_id": str(r["machine_id"]) if r["machine_id"] else None,
            "last_recorded_at": iso_z(r["last_recorded_at"]) if r["last_recorded_at"] else None,
            "last_received_at": iso_z(r["last_received_at"]) if r["last_received_at"] else None,
        }
        for r in rows
    ]


def latest_clean(conn: Connection) -> list[dict]:
    """The most recent clean point of each device, with the device's current machine."""
    rows = conn.execute(
        text(
            "SELECT latest.*, cur.machine_id AS current_machine_id FROM device d "
            "CROSS JOIN LATERAL ("
            + select_points("p.device_id = d.id AND COALESCE(q.flags, '{}') = '{}'")
            + " ORDER BY p.recorded_at DESC, p.id DESC LIMIT 1) latest "
            "LEFT JOIN assignment cur ON cur.device_id = d.id AND cur.valid @> now() "
            "ORDER BY d.name"
        )
    ).mappings()
    out = []
    for r in rows:
        item = point_json(r)
        item["current_machine_id"] = (
            str(r["current_machine_id"]) if r["current_machine_id"] else None
        )
        out.append(item)
    return out
