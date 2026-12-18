"""Database side of the quality engine (spec gps-quality, design D7/D8).

Reads points and stored flags, runs the pure engine, and writes `point_quality`.
Raw `gps_point` rows are only ever read here.
"""

import bisect
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, text

from farmtwin.quality import engine as qe


@dataclass(frozen=True)
class AllSettings:
    quality: qe.QualitySettings
    segment_gap_s: float
    backfill_threshold_s: float
    # farm planning (change backend-farm-planning)
    walk_speed_limit_kmh: float = 15.0
    section_tolerance_m: float = 0.5
    bigha_m2: float | None = None

    def flags_differ_from(self, other: AllSettings) -> bool:
        """Whether flags computed with these settings may differ from `other`'s."""
        return (
            self.quality != other.quality or self.walk_speed_limit_kmh != other.walk_speed_limit_kmh
        )


SETTING_NAMES = (
    "accuracy_threshold_m",
    "default_speed_limit_kmh",
    "max_spike_run",
    "future_tolerance_s",
    "segment_gap_s",
    "backfill_threshold_s",
    "walk_speed_limit_kmh",
    "section_tolerance_m",
    "bigha_m2",
)


def load_settings(conn: Connection) -> AllSettings:
    r = conn.execute(text("SELECT * FROM settings WHERE id = 1")).mappings().one()
    return AllSettings(
        quality=qe.QualitySettings(
            accuracy_threshold_m=r["accuracy_threshold_m"],
            default_speed_limit_kmh=r["default_speed_limit_kmh"],
            max_spike_run=r["max_spike_run"],
            future_tolerance_s=r["future_tolerance_s"],
        ),
        segment_gap_s=r["segment_gap_s"],
        backfill_threshold_s=r["backfill_threshold_s"],
        walk_speed_limit_kmh=r["walk_speed_limit_kmh"],
        section_tolerance_m=r["section_tolerance_m"],
        bigha_m2=r["bigha_m2"],
    )


def lock_device(conn: Connection, device_id: uuid.UUID) -> None:
    """Serialise flag computation per device for the rest of the transaction, so two
    concurrent uploads from one phone can never interleave their recomputations."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"farmtwin-quality:{device_id}"},
    )


class _SpeedLimits:
    """Speed limit for the step ending at a point (spec gps-quality): the walk limit
    for points with a walk_id, else the max speed of the machine the device was on at
    that time (None = use the default limit)."""

    def __init__(self, conn: Connection, device_id: uuid.UUID, walk_limit_kmh: float) -> None:
        self._walk_limit = walk_limit_kmh
        rows = conn.execute(
            text(
                "SELECT lower(a.valid), upper(a.valid), m.max_speed_kmh "
                "FROM assignment a JOIN machine m ON m.id = a.machine_id "
                "WHERE a.device_id = :d ORDER BY lower(a.valid)"
            ),
            {"d": device_id},
        ).all()
        self._starts = [r[0] for r in rows]
        self._rows = rows

    def __call__(self, p: qe.QPoint) -> float | None:
        if p.walk_id is not None:
            return self._walk_limit
        i = bisect.bisect_right(self._starts, p.recorded_at) - 1
        if i < 0:
            return None
        _, end, speed = self._rows[i]
        return speed if end is None or p.recorded_at < end else None


_POINT_COLS = (
    "p.id, p.recorded_at, p.received_at, p.lat, p.lon, p.accuracy_m, p.walk_id, "
    "COALESCE(q.flags, '{}') AS flags"
)
_FROM = "FROM gps_point p LEFT JOIN point_quality q ON q.point_id = p.id WHERE p.device_id = :d"


def _stored(row) -> tuple[qe.QPoint, qe.Flags]:
    return qe.QPoint(*row[:7]), frozenset(row[7])


def _fetchers(conn: Connection, device_id: uuid.UUID):
    def before(key, count):
        rows = conn.execute(
            text(
                f"SELECT {_POINT_COLS} {_FROM} AND (p.recorded_at, p.id) < (:t, :i) "
                "ORDER BY p.recorded_at DESC, p.id DESC LIMIT :n"
            ),
            {"d": device_id, "t": key[0], "i": uuid.UUID(int=key[1]), "n": count},
        ).all()
        return [_stored(r) for r in reversed(rows)]

    def from_(key, count):
        cond = "" if key is None else " AND (p.recorded_at, p.id) >= (:t, :i)"
        params = {"d": device_id, "n": count}
        if key is not None:
            params |= {"t": key[0], "i": uuid.UUID(int=key[1])}
        rows = conn.execute(
            text(f"SELECT {_POINT_COLS} {_FROM}{cond} ORDER BY p.recorded_at, p.id LIMIT :n"),
            params,
        ).all()
        return [_stored(r) for r in rows]

    return before, from_


def _write(conn: Connection, flags: dict[uuid.UUID, qe.Flags]) -> None:
    """Insert or update point_quality rows (flags stored sorted, for stable output)."""
    if not flags:
        return
    conn.execute(
        text(
            "INSERT INTO point_quality (point_id, flags) VALUES (:p, :f) "
            "ON CONFLICT (point_id) DO UPDATE SET flags = EXCLUDED.flags, computed_at = now()"
        ),
        [{"p": pid, "f": sorted(f)} for pid, f in flags.items()],
    )


@dataclass(frozen=True)
class FlagChange:
    id: uuid.UUID
    flags: list[str]


def update_after_insert(
    conn: Connection,
    device_id: uuid.UUID,
    new_points: Sequence[qe.QPoint],
    settings: AllSettings,
) -> tuple[dict[uuid.UUID, qe.Flags], list[FlagChange]]:
    """Windowed recomputation after inserting `new_points` (already in gps_point,
    same transaction). Returns the new points' flags, and the changes to flags of
    points stored earlier (for the live feed's flags_changed event)."""
    if not new_points:
        return {}, []
    before, from_ = _fetchers(conn, device_id)
    # remember stored flags of old points the window may touch, to report changes
    seen: dict[uuid.UUID, qe.Flags] = {}

    def from_recording(key, count):
        rows = from_(key, count)
        for p, f in rows:
            seen.setdefault(p.id, f)
        return rows

    result = qe.recompute_after_insert(
        new_points,
        before,
        from_recording,
        settings.quality,
        _SpeedLimits(conn, device_id, settings.walk_speed_limit_kmh),
    )
    new_ids = {p.id for p in new_points}
    changed = {
        pid: f for pid, f in result.items() if pid in new_ids or seen.get(pid, qe.NO_FLAGS) != f
    }
    _write(conn, changed)
    changes = [FlagChange(pid, sorted(f)) for pid, f in changed.items() if pid not in new_ids]
    return {pid: result[pid] for pid in new_ids}, changes


def recompute_devices(
    conn: Connection, device_ids: Iterable[uuid.UUID] | None = None
) -> list[FlagChange]:
    """Full recomputation (settings, machine speed or assignment changed).
    Returns every point whose flags changed."""
    all_settings = load_settings(conn)
    settings = all_settings.quality
    if device_ids is None:
        device_ids = [r[0] for r in conn.execute(text("SELECT id FROM device ORDER BY id"))]
    changes: list[FlagChange] = []
    for device_id in device_ids:
        lock_device(conn, device_id)
        _, from_ = _fetchers(conn, device_id)
        stored: dict[uuid.UUID, qe.Flags] = {}

        def fetch(key, count, from_=from_, stored=stored):
            rows = from_(key, count)
            for p, f in rows:
                stored[p.id] = f
            return [p for p, _ in rows]

        batch: dict[uuid.UUID, qe.Flags] = {}
        limits = _SpeedLimits(conn, device_id, all_settings.walk_speed_limit_kmh)
        for pid, f in qe.compute_flags_chunked(fetch, settings, limits):
            if stored.get(pid) != f:
                batch[pid] = f
                changes.append(FlagChange(pid, sorted(f)))
            if len(batch) >= 5000:
                _write(conn, batch)
                batch = {}
        _write(conn, batch)
    return changes


def as_qpoints(rows: Iterable[tuple]) -> list[qe.QPoint]:
    """(id, recorded_at, received_at, lat, lon, accuracy_m[, walk_id]) rows → QPoints."""
    return [qe.QPoint(*r) for r in rows]


NOTIFY_CHANNEL = "farmtwin_flags"
_NOTIFY_CHUNK = 100  # keeps each payload far below PostgreSQL's 8000-byte limit


def notify_changes(conn: Connection, changes: Sequence[FlagChange]) -> None:
    """Tell running servers about flag changes made outside them (e.g. by the admin
    tool). Notifications are delivered only if and when the transaction commits."""
    import json

    for i in range(0, len(changes), _NOTIFY_CHUNK):
        payload = json.dumps(
            {
                "points": [
                    {"id": str(c.id), "flags": c.flags} for c in changes[i : i + _NOTIFY_CHUNK]
                ]
            }
        )
        conn.execute(text("SELECT pg_notify(:ch, :p)"), {"ch": NOTIFY_CHANNEL, "p": payload})


def update_settings(conn: Connection, **values: float | int | None) -> tuple[AllSettings, bool]:
    """Change settings; returns (new settings, whether flags must be recomputed).
    Only `bigha_m2` may be set to None (= not configured)."""
    unknown = set(values) - set(SETTING_NAMES)
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
    if not values:
        return load_settings(conn), False
    nulls = {k for k, v in values.items() if v is None} - {"bigha_m2"}
    if nulls:
        raise ValueError(f"These settings cannot be unset: {', '.join(sorted(nulls))}")
    old = load_settings(conn)
    assignments = ", ".join(f"{k} = :{k}" for k in values)
    conn.execute(
        text(f"UPDATE settings SET {assignments}, updated_at = now() WHERE id = 1"), values
    )
    new = load_settings(conn)  # CHECK constraints reject invalid values
    return new, new.flags_differ_from(old)
