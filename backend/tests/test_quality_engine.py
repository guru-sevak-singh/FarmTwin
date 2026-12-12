import math
import uuid
from datetime import timedelta

import pytest

from farmtwin.quality.engine import (
    ACCURACY_UNKNOWN,
    FUTURE_TIMESTAMP,
    IMPOSSIBLE_JUMP,
    LOW_ACCURACY,
    QPoint,
    QualitySettings,
    compute_flags,
    distance_m,
    implied_speed_kmh,
)

from .quality_helpers import T0, at, ordered

S = QualitySettings()


def flags_of(points, settings=S, limit=None):
    return compute_flags(ordered(points), settings, limit)


def test_geodesic_distance_is_accurate():
    # Reference: 1 degree of latitude between 30 and 31 N on WGS84 is 110,861.7 m
    # (meridian arc). A spherical/haversine formula would be off by about 0.3 %.
    a = QPoint(uuid.uuid4(), T0, T0, 30.0, 76.0, 5.0)
    b = QPoint(uuid.uuid4(), T0, T0, 31.0, 76.0, 5.0)
    assert distance_m(a, b) == pytest.approx(110_861.7, abs=1.0)


def test_single_spike():
    a, b, c = at(0, 0, 0), at(300, 0, 5), at(10, 0, 10)
    f = flags_of([a, b, c])
    assert f[b.id] == {IMPOSSIBLE_JUMP}
    assert not f[a.id] and not f[c.id]


def test_short_multipath_excursion_of_three():
    track = [at(i, 0, i) for i in range(5)]
    excursion = [at(5, 200, 5), at(6, 201, 6), at(7, 200, 7)]
    back = [at(8 + i, 0, 8 + i) for i in range(5)]
    f = flags_of(track + excursion + back)
    assert all(f[p.id] == {IMPOSSIBLE_JUMP} for p in excursion)
    assert not any(f[p.id] for p in track + back)


def test_excursion_longer_than_n_is_not_flagged():
    s = QualitySettings(max_spike_run=2)
    track = [at(0, 0, 0)]
    excursion = [at(1, 200, 1), at(2, 200, 2), at(3, 200, 3)]
    back = [at(4, 0, 4), at(5, 0, 5)]
    f = flags_of(track + excursion + back, s)
    assert not any(f[p.id] for p in excursion)


def test_genuine_relocation_after_gap_not_flagged():
    before = [at(i * 3, 0, i * 5) for i in range(5)]
    after = [at(5000 + i * 3, 0, 7200 + i * 5) for i in range(5)]
    f = flags_of(before + after)
    assert not any(f.values())


def test_sustained_fast_move_without_return_not_flagged():
    # Phone carried in a car: sudden fast motion that never comes back
    before = [at(0, 0, i) for i in range(3)]
    drive = [at(25 * i, 0, 3 + i) for i in range(1, 20)]  # 90 km/h
    f = flags_of(before + drive)
    assert not any(f.values())


def test_parked_jitter_not_flagged():
    jitter = [(0, 0), (3, 1), (-1, 3), (2, -2), (4, 0), (0, 4), (-3, -1)]
    pts = [at(x, y, t) for t, (x, y) in enumerate(jitter)]
    assert not any(flags_of(pts).values())


def test_accuracy_threshold_boundaries():
    at_thr, above, unknown = at(0, 0, 0, acc=20), at(1, 0, 10, acc=35), at(2, 0, 20, acc=None)
    f = flags_of([at_thr, above, unknown])
    assert f[at_thr.id] == set()
    assert f[above.id] == {LOW_ACCURACY}
    assert f[unknown.id] == {ACCURACY_UNKNOWN}


def test_machine_speed_limit_used():
    # 35 km/h out and back: flagged under a 30 km/h machine limit, not under the default 40
    v = 35 / 3.6
    a, b, c = at(0, 0, 0, acc=0), at(v * 10, 0, 10, acc=0), at(0, 0, 20, acc=0)
    assert implied_speed_kmh(a, b) == pytest.approx(35, rel=1e-3)
    assert flags_of([a, b, c], limit=lambda p: 30.0)[b.id] == {IMPOSSIBLE_JUMP}
    assert not flags_of([a, b, c], limit=lambda p: None)[b.id]


def test_future_timestamp():
    p = at(0, 0, 0, received_delay_s=-2 * 3600)  # recorded 2 h after server received it
    q = at(0, 0, 10, received_delay_s=-299)
    f = flags_of([p, q])
    assert f[p.id] == {FUTURE_TIMESTAMP}
    assert f[q.id] == set()


def test_same_time_different_place_is_infinite_speed():
    a = at(0, 0, 0)
    b = at(100, 0, 0)
    assert math.isinf(implied_speed_kmh(a, b))


def test_low_accuracy_points_ignored_by_jump_detection():
    a, bad, c = at(0, 0, 0), at(500, 0, 5, acc=80), at(5, 0, 10)
    f = flags_of([a, bad, c])
    assert f[bad.id] == {LOW_ACCURACY}  # not also impossible_jump
    assert not f[a.id] and not f[c.id]


def test_raw_values_untouched():
    a, b, c = at(0, 0, 0), at(300, 0, 5), at(10, 0, 10)
    before = (b.lat, b.lon, b.accuracy_m, b.recorded_at)
    flags_of([a, b, c])
    assert (b.lat, b.lon, b.accuracy_m, b.recorded_at) == before


def test_unsorted_input_rejected():
    a, b = at(0, 0, 10), at(0, 0, 0)
    with pytest.raises(ValueError, match="sorted"):
        compute_flags([a, b], S)


def test_ties_broken_by_id():
    t = at(0, 0, 0)
    twin = type(t)(
        id=uuid.UUID(int=t.id.int ^ 1),
        recorded_at=t.recorded_at,
        received_at=t.received_at + timedelta(0),
        lat=t.lat,
        lon=t.lon,
        accuracy_m=t.accuracy_m,
    )
    assert flags_of([t, twin]) == flags_of([twin, t])
