"""Point upload (spec gps-ingestion, design D5/D6).

Everything happens in the caller's transaction: insert, duplicate/conflict detection,
conflict logging and quality flags. The live feed is told only after commit.
"""

import logging
import math
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.dialects.postgresql import insert

from farmtwin.db.tables import gps_point, upload_conflict
from farmtwin.ingest.validation import ValidPoint, validate_batch
from farmtwin.quality import engine as qe
from farmtwin.services import quality

log = logging.getLogger(__name__)

_VALUE_FIELDS = (
    "recorded_at",
    "lat",
    "lon",
    "altitude_m",
    "accuracy_m",
    "vertical_accuracy_m",
    "speed_mps",
    "bearing_deg",
    "battery_pct",
    "provider",
    "walk_id",
)


@dataclass
class UploadResult:
    accepted: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    server_time: datetime = field(default_factory=lambda: datetime.now(UTC))
    # for the live feed, after commit:
    new_points: list[dict[str, Any]] = field(default_factory=list)
    flag_changes: list[quality.FlagChange] = field(default_factory=list)

    def response(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "duplicates": self.duplicates,
            "conflicts": self.conflicts,
            "rejected": self.rejected,
            "server_time": iso_z(self.server_time),
        }


def iso_z(dt: datetime) -> str:
    """UTC ISO-8601 with a Z suffix and millisecond precision kept as stored."""
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _same(stored: dict[str, Any], p: ValidPoint, device_id: uuid.UUID) -> bool:
    if stored["device_id"] != device_id:
        return False
    for name in _VALUE_FIELDS:
        a, b = stored[name], getattr(p, name)
        if isinstance(a, float) and isinstance(b, float):
            if not (a == b or (math.isnan(a) and math.isnan(b))):
                return False
        elif a != b:
            return False
    return True


def upload(conn: Connection, device_id: uuid.UUID, items: list[Any]) -> UploadResult:
    result = UploadResult()
    valid, rejected = validate_batch(items)
    result.rejected = [{"id": r.id, "reason": r.reason} for r in rejected]
    if not valid:
        return result

    quality.lock_device(conn, device_id)
    rows = [
        {
            "id": p.id,
            "device_id": device_id,
            **{name: getattr(p, name) for name in _VALUE_FIELDS},
            "raw": p.raw,
        }
        for p in valid
    ]
    inserted = {
        r[0]
        for r in conn.execute(
            insert(gps_point)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(gps_point.c.id)
        )
    }

    others = [p for p in valid if p.id not in inserted]
    stored = {}
    if others:
        stored = {
            r["id"]: dict(r)
            for r in conn.execute(
                text(
                    f"SELECT id, device_id, {', '.join(_VALUE_FIELDS)} "
                    "FROM gps_point WHERE id = ANY(:ids)"
                ),
                {"ids": [p.id for p in others]},
            ).mappings()
        }

    first_copy: set[uuid.UUID] = set()
    conflict_rows = []
    for p in valid:
        echo = p.raw["id"]
        if p.id in inserted and p.id not in first_copy:
            first_copy.add(p.id)
            result.accepted.append(echo)
            continue
        original = stored.get(p.id) or next(r for r in rows if r["id"] == p.id)
        if _same(original, p, device_id):
            result.duplicates.append(echo)
        else:
            result.conflicts.append(echo)
            conflict_rows.append({"point_id": p.id, "device_id": device_id, "payload": p.raw})
    if conflict_rows:
        conn.execute(upload_conflict.insert(), conflict_rows)
        log.warning(
            "Device %s sent %d point(s) whose IDs exist with different values; "
            "originals kept, payloads saved in upload_conflict",
            device_id,
            len(conflict_rows),
        )

    if inserted:
        new_rows = conn.execute(
            text(
                "SELECT id, recorded_at, received_at, lat, lon, accuracy_m, walk_id "
                "FROM gps_point WHERE id = ANY(:ids) ORDER BY recorded_at, id"
            ),
            {"ids": list(inserted)},
        ).all()
        settings = quality.load_settings(conn)
        new_flags, result.flag_changes = quality.update_after_insert(
            conn, device_id, quality.as_qpoints(new_rows), settings
        )
        result.new_points = _live_points(conn, list(inserted), new_flags, settings)
    return result


def _live_points(
    conn: Connection,
    ids: list[uuid.UUID],
    flags: dict[uuid.UUID, qe.Flags],
    settings: quality.AllSettings,
) -> list[dict[str, Any]]:
    """Newly accepted points in history format (plus `backfill`), by recorded_at."""
    from farmtwin.services.history import point_json, select_points  # avoid import cycle

    rows = conn.execute(
        text(select_points("p.id = ANY(:ids)") + " ORDER BY p.recorded_at, p.id"),
        {"ids": ids},
    ).mappings()
    out = []
    for r in rows:
        item = point_json(r, flags=sorted(flags.get(r["id"], ())))
        lag = (r["received_at"] - r["recorded_at"]).total_seconds()
        item["backfill"] = lag > settings.backfill_threshold_s
        out.append(item)
    return out
