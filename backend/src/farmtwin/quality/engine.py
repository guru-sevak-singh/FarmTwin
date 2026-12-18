"""GPS quality engine (spec gps-quality, design D7).

A pure, deterministic function of (points sorted by recorded_at then id, settings,
speed limits). It never touches raw data; it only returns flags. That makes flags
recomputable at any time and independent of the order points arrived in.

Jump rule, per device, over "candidate" points (those without accuracy/future flags):

* implied speed between a and b = max(0, d - acc_a - acc_b) / dt, where d is the
  geodesic distance on WGS84 (Karney's method via pyproj). dt == 0 with a positive
  adjusted distance counts as infinite speed.
* The scan keeps an *anchor*: the last accepted (unflagged) candidate. When the step
  from the anchor into point i exceeds the limit, look ahead for the smallest
  j <= i+N-1 such that the step out of j exceeds the limit AND the bridge from the
  anchor straight to j+1 does not. If found, points i..j are a spike/excursion and
  are flagged `impossible_jump`; j+1 becomes the anchor. If not found, the move is a
  genuine relocation (it never returns), so i is accepted and becomes the anchor.

Every unflagged candidate becomes the anchor when the scan reaches it. So the scan's
state after an unflagged point P is fully described by P; `recompute_window` relies
on this to recompute only a window around new points and still get exactly the
same result as a full recomputation.
"""

import math
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from pyproj import Geod

LOW_ACCURACY = "low_accuracy"
ACCURACY_UNKNOWN = "accuracy_unknown"
IMPOSSIBLE_JUMP = "impossible_jump"
FUTURE_TIMESTAMP = "future_timestamp"
ALL_FLAGS = frozenset({LOW_ACCURACY, ACCURACY_UNKNOWN, IMPOSSIBLE_JUMP, FUTURE_TIMESTAMP})

Flags = frozenset[str]
NO_FLAGS: Flags = frozenset()

_GEOD = Geod(ellps="WGS84")


@dataclass(frozen=True, slots=True)
class QualitySettings:
    accuracy_threshold_m: float = 20.0
    default_speed_limit_kmh: float = 40.0
    max_spike_run: int = 5  # N
    future_tolerance_s: float = 300.0

    def __post_init__(self) -> None:
        if self.accuracy_threshold_m < 0:
            raise ValueError("accuracy_threshold_m must be >= 0")
        if self.default_speed_limit_kmh <= 0:
            raise ValueError("default_speed_limit_kmh must be > 0")
        if self.max_spike_run < 1:
            raise ValueError("max_spike_run must be >= 1")
        if self.future_tolerance_s < 0:
            raise ValueError("future_tolerance_s must be >= 0")


@dataclass(frozen=True, slots=True)
class QPoint:
    """The fields the engine needs from one stored point."""

    id: uuid.UUID
    recorded_at: datetime
    received_at: datetime
    lat: float
    lon: float
    accuracy_m: float | None
    # Set for points recorded during a boundary walk. The engine itself ignores it;
    # the caller's speed-limit function uses it to pick the walk limit (design D9).
    walk_id: uuid.UUID | None = None


def sort_key(p: QPoint) -> tuple[datetime, int]:
    # uuid.int order == PostgreSQL's uuid ordering (bytewise, big-endian)
    return (p.recorded_at, p.id.int)


# Speed limit in km/h for the step that ends at the given point. The caller resolves
# it from the point: the walk limit for walk points, otherwise the machine assigned at
# that point's recorded_at (or None for "use default").
SpeedLimitFn = Callable[[QPoint], float | None]


def distance_m(a: QPoint, b: QPoint) -> float:
    _, _, d = _GEOD.inv(a.lon, a.lat, b.lon, b.lat)
    return d


def implied_speed_kmh(a: QPoint, b: QPoint) -> float:
    adjusted = max(0.0, distance_m(a, b) - (a.accuracy_m or 0.0) - (b.accuracy_m or 0.0))
    dt = abs((b.recorded_at - a.recorded_at).total_seconds())
    if dt == 0:
        return math.inf if adjusted > 0 else 0.0
    return adjusted / dt * 3.6


def point_flags(p: QPoint, s: QualitySettings) -> Flags:
    """Flags that depend on the point alone."""
    flags = set()
    if p.accuracy_m is None:
        flags.add(ACCURACY_UNKNOWN)
    elif p.accuracy_m > s.accuracy_threshold_m:
        flags.add(LOW_ACCURACY)
    if (p.recorded_at - p.received_at).total_seconds() > s.future_tolerance_s:
        flags.add(FUTURE_TIMESTAMP)
    return frozenset(flags)


def compute_flags(
    points: Sequence[QPoint],
    settings: QualitySettings,
    speed_limit: SpeedLimitFn | None = None,
) -> dict[uuid.UUID, Flags]:
    """Flags for every point. `points` must be sorted by `sort_key`.

    The first candidate is always treated as the starting anchor (never jump-flagged).
    """
    _check_sorted(points)
    result: dict[uuid.UUID, Flags] = {p.id: point_flags(p, settings) for p in points}
    cands = [p for p in points if not result[p.id]]

    def exceeds(a: QPoint, b: QPoint) -> bool:
        limit = speed_limit(b) if speed_limit else None
        if limit is None:
            limit = settings.default_speed_limit_kmh
        return implied_speed_kmh(a, b) > limit

    n = settings.max_spike_run
    m = len(cands)
    anchor = 0
    i = 1
    while i < m:
        if exceeds(cands[anchor], cands[i]):
            spike_end = None
            for j in range(i, min(i + n, m - 1)):  # j+1 must exist
                if exceeds(cands[j], cands[j + 1]) and not exceeds(cands[anchor], cands[j + 1]):
                    spike_end = j
                    break
            if spike_end is not None:
                for k in range(i, spike_end + 1):
                    result[cands[k].id] = result[cands[k].id] | {IMPOSSIBLE_JUMP}
                anchor = spike_end + 1
                i = spike_end + 2
                continue
        anchor = i
        i += 1
    return result


@dataclass(frozen=True, slots=True)
class WindowResult:
    """Flags for a window of points; `converged` False means the window was too short
    to prove that points after it are unaffected, so the caller must extend it."""

    flags: dict[uuid.UUID, Flags]
    converged: bool


def window_start(
    points_before: Sequence[QPoint],
    stored_flags: Mapping[uuid.UUID, Flags],
    settings: QualitySettings,
) -> int | None:
    """Index in `points_before` (sorted points recorded before the earliest new point)
    at which a window recomputation may safely start, or None if there is no such
    point in `points_before` (then fetch more history, or start from the beginning).

    The start must be a stored-unflagged point with at least N+1 candidates between it
    and the new points: no spike lookahead from an entry at or before it can reach
    the new points, so its accepted status and the scan state there are unchanged.
    """
    need = settings.max_spike_run + 1
    seen = 0
    for idx in range(len(points_before) - 1, -1, -1):
        p = points_before[idx]
        f = stored_flags.get(p.id, NO_FLAGS)
        if f - {IMPOSSIBLE_JUMP}:  # not a candidate
            continue
        if seen >= need and not f:
            return idx
        seen += 1
    return None


def recompute_window(
    window: Sequence[QPoint],
    stored_flags: Mapping[uuid.UUID, Flags],
    new_ids: set[uuid.UUID],
    settings: QualitySettings,
    speed_limit: SpeedLimitFn | None = None,
    window_reaches_end: bool = False,
) -> WindowResult:
    """Recompute flags for `window` (sorted), which starts at a `window_start` point
    (or the device's first point) and extends past the latest new point.

    Convergence: after the last new point, the first candidate that is unflagged in
    both the new result and the stored flags puts the scan in the same state as the
    stored full run, so everything after it is unchanged. Flags returned cover the
    window up to that point (or the whole window if it reaches the device's end).
    """
    flags = compute_flags(window, settings, speed_limit)
    last_new = max((i for i, p in enumerate(window) if p.id in new_ids), default=-1)
    # Candidates (by the new result) after each index: decisions about points up to P
    # look ahead at most N candidates past P, so the window must hold N+1 candidates
    # after P (or reach the device's end) for P's result to be final.
    is_cand = [not (flags[p.id] - {IMPOSSIBLE_JUMP}) for p in window]
    cands_after = [0] * len(window)
    running = 0
    for idx in range(len(window) - 1, -1, -1):
        cands_after[idx] = running
        running += is_cand[idx]
    need_after = settings.max_spike_run + 1
    for idx in range(last_new + 1, len(window)):
        p = window[idx]
        if cands_after[idx] < need_after and not window_reaches_end:
            break
        if not flags[p.id] and not stored_flags.get(p.id, NO_FLAGS):
            return WindowResult({q.id: flags[q.id] for q in window[: idx + 1]}, True)
    if window_reaches_end:
        return WindowResult(flags, True)
    return WindowResult(flags, False)


def _check_sorted(points: Sequence[QPoint]) -> None:
    for a, b in zip(points, points[1:], strict=False):
        if sort_key(a) > sort_key(b):
            raise ValueError("points must be sorted by (recorded_at, id)")


# --- Incremental driver (used by the upload path and by the property tests) ---------

Stored = tuple[QPoint, Flags]
# Latest `count` stored points strictly before `key`, sorted ascending.
FetchBefore = Callable[[tuple[datetime, int], int], Sequence[Stored]]
# First `count` stored points at or after `key`, sorted ascending (includes new points).
FetchFrom = Callable[[tuple[datetime, int], int], Sequence[Stored]]


def recompute_after_insert(
    new_points: Sequence[QPoint],
    fetch_before: FetchBefore,
    fetch_from: FetchFrom,
    settings: QualitySettings,
    speed_limit: SpeedLimitFn | None = None,
) -> dict[uuid.UUID, Flags]:
    """Flags for every point whose flags may differ after inserting `new_points`
    (which must already be stored, with any placeholder flags). Points not in the
    result keep their stored flags. Equal to a full `compute_flags` over the device."""
    if not new_points:
        return {}
    new_ids = {p.id for p in new_points}
    first_key = min(sort_key(p) for p in new_points)

    before_count = 4 * (settings.max_spike_run + 1) + 16
    while True:
        before = list(fetch_before(first_key, before_count))
        start = window_start([p for p, _ in before], {p.id: f for p, f in before}, settings)
        if start is not None:
            head = before[start:]
            break
        if len(before) < before_count:  # reached the device's first point
            head = before
            break
        before_count *= 2

    after_count = len(new_points) + 4 * (settings.max_spike_run + 1) + 16
    while True:
        tail = list(fetch_from(first_key, after_count))
        reaches_end = len(tail) < after_count
        # New points can be spread far apart in time: the window must hold all of them.
        if not reaches_end and not new_ids <= {p.id for p, _ in tail}:
            after_count *= 2
            continue
        window = head + tail
        res = recompute_window(
            [p for p, _ in window],
            {p.id: f for p, f in window if p.id not in new_ids},
            new_ids,
            settings,
            speed_limit,
            window_reaches_end=reaches_end,
        )
        if res.converged:
            return res.flags
        after_count *= 2


def compute_flags_chunked(
    fetch_from: Callable[[tuple[datetime, int] | None, int], Sequence[QPoint]],
    settings: QualitySettings,
    speed_limit: SpeedLimitFn | None = None,
    chunk: int = 20_000,
):
    """Full recomputation for one device without loading every point at once.

    `fetch_from(key, count)` returns up to `count` points at or after `key` (None =
    from the first point), sorted. Yields (point id, flags) for every point, exactly
    as `compute_flags` over the whole device would. Each new chunk starts at a point
    that is final and unflagged, which is a valid scan anchor (see module docstring).
    """
    key = None
    need_after = settings.max_spike_run + 1
    size = max(chunk, 4 * need_after)
    while True:
        window = list(fetch_from(key, size))
        flags = compute_flags(window, settings, speed_limit)
        if len(window) < size:
            yield from ((p.id, flags[p.id]) for p in window)
            return
        is_cand = [not (flags[p.id] - {IMPOSSIBLE_JUMP}) for p in window]
        after = 0
        restart = None
        for idx in range(len(window) - 1, 0, -1):
            if after >= need_after and not flags[window[idx].id]:
                restart = idx
                break
            after += is_cand[idx]
        if restart is None:  # no safe restart point in this window: take a bigger one
            size *= 2
            continue
        yield from ((p.id, flags[p.id]) for p in window[:restart])
        key = sort_key(window[restart])
