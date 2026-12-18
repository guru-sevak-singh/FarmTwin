"""Per-point validation for uploads (spec gps-ingestion, design D6).

Each point is validated on its own, so one bad point never rejects the whole batch.
Only values that cannot be stored meaningfully are rejected; plausibility problems
are left to the quality engine, which flags them instead.
"""

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

MAX_BATCH = 500

# (field name, minimum, maximum, maximum is exclusive)
_RANGES: dict[str, tuple[float, float, bool]] = {
    "lat": (-90.0, 90.0, False),
    "lon": (-180.0, 180.0, False),
    "accuracy_m": (0.0, math.inf, False),
    "vertical_accuracy_m": (0.0, math.inf, False),
    "speed_mps": (0.0, math.inf, False),
    "bearing_deg": (0.0, 360.0, True),
    "battery_pct": (0.0, 100.0, False),
}
_OPTIONAL_NUMBERS = (
    "altitude_m",
    "accuracy_m",
    "vertical_accuracy_m",
    "speed_mps",
    "bearing_deg",
    "battery_pct",
)
# Fields kept from the payload; anything else is ignored (but preserved in `raw`).
KNOWN_FIELDS = ("id", "recorded_at", "lat", "lon", *_OPTIONAL_NUMBERS, "provider", "walk_id")


@dataclass(frozen=True, slots=True)
class ValidPoint:
    id: uuid.UUID
    recorded_at: datetime  # always timezone-aware UTC
    lat: float
    lon: float
    altitude_m: float | None
    accuracy_m: float | None
    vertical_accuracy_m: float | None
    speed_mps: float | None
    bearing_deg: float | None
    battery_pct: float | None
    provider: str | None
    walk_id: uuid.UUID | None  # boundary walk the point belongs to (spec gps-ingestion)
    raw: dict[str, Any]  # the point exactly as received


@dataclass(frozen=True, slots=True)
class Rejected:
    id: str | None  # echoed back as sent, so the phone can match it
    reason: str


class _Invalid(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason


def _number(value: Any, name: str) -> float:
    # bool is a subclass of int: reject it explicitly
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _Invalid(f"{name}_not_a_number")
    f = float(value)
    if not math.isfinite(f):
        raise _Invalid(f"{name}_not_finite")
    if name in _RANGES:
        lo, hi, hi_exclusive = _RANGES[name]
        if f < lo or f > hi or (hi_exclusive and f == hi):
            raise _Invalid(f"{name}_out_of_range")
    return f


def _recorded_at(value: Any) -> datetime:
    if not isinstance(value, str):
        raise _Invalid("recorded_at_invalid")
    text = value.strip()
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        raise _Invalid("recorded_at_invalid") from None
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise _Invalid("recorded_at_no_timezone")
    return dt.astimezone(UTC)


def _walk_id(value: Any) -> uuid.UUID | None:
    """Optional; absent or null means the point is not part of a walk."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise _Invalid("walk_id_invalid")
    try:
        return uuid.UUID(value)
    except ValueError:
        raise _Invalid("walk_id_invalid") from None


def validate_point(item: Any) -> ValidPoint | Rejected:
    if not isinstance(item, dict):
        return Rejected(None, "not_an_object")
    raw_id = item.get("id")
    echo_id = raw_id if isinstance(raw_id, str) else None
    try:
        if raw_id is None:
            raise _Invalid("id_missing")
        if not isinstance(raw_id, str):
            raise _Invalid("id_invalid")
        try:
            point_id = uuid.UUID(raw_id)
        except ValueError:
            raise _Invalid("id_invalid") from None
        for required in ("recorded_at", "lat", "lon"):
            if item.get(required) is None:
                raise _Invalid(f"{required}_missing")
        recorded_at = _recorded_at(item["recorded_at"])
        lat = _number(item["lat"], "lat")
        lon = _number(item["lon"], "lon")
        optional = {
            name: (None if item.get(name) is None else _number(item[name], name))
            for name in _OPTIONAL_NUMBERS
        }
        provider = item.get("provider")
        if provider is not None and not isinstance(provider, str):
            raise _Invalid("provider_invalid")
        walk_id = _walk_id(item.get("walk_id"))
    except _Invalid as e:
        return Rejected(echo_id, e.reason)
    return ValidPoint(
        id=point_id,
        recorded_at=recorded_at,
        lat=lat,
        lon=lon,
        provider=provider,
        walk_id=walk_id,
        raw=item,
        **optional,
    )


def validate_batch(items: list[Any]) -> tuple[list[ValidPoint], list[Rejected]]:
    """Validate every point; return (valid points, rejected points) in input order."""
    valid: list[ValidPoint] = []
    rejected: list[Rejected] = []
    for item in items:
        result = validate_point(item)
        (valid if isinstance(result, ValidPoint) else rejected).append(result)
    return valid, rejected
