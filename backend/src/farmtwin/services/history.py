"""Track history queries and the JSON shape of a point (spec track-history)."""

from typing import Any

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
