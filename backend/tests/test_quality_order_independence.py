"""Task 5.2: flags are identical for any arrival order and batch split.

Simulates the server: points arrive in random batches, each batch is inserted into
a sorted store and flags are updated with the same incremental driver the upload
path uses (`recompute_after_insert`). The end result must equal one full
`compute_flags` run over all points in recorded order.
"""

import bisect
import uuid
from datetime import timedelta

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from farmtwin.quality.engine import (
    QPoint,
    QualitySettings,
    compute_flags,
    recompute_after_insert,
    sort_key,
)

from .quality_helpers import T0, at


class Store:
    def __init__(self) -> None:
        self.keys: list = []
        self.points: list[QPoint] = []
        self.flags: dict[uuid.UUID, frozenset[str]] = {}

    def insert(self, batch: list[QPoint]) -> None:
        for p in batch:
            k = sort_key(p)
            i = bisect.bisect_left(self.keys, k)
            self.keys.insert(i, k)
            self.points.insert(i, p)
            self.flags[p.id] = frozenset({"placeholder"})

    def before(self, key, count):
        i = bisect.bisect_left(self.keys, key)
        return [(p, self.flags[p.id]) for p in self.points[max(0, i - count) : i]]

    def from_(self, key, count):
        i = bisect.bisect_left(self.keys, key)
        return [(p, self.flags[p.id]) for p in self.points[i : i + count]]


@st.composite
def tracks(draw):
    """A random track with jitter, spikes, excursions, gaps, relocations, bad accuracy,
    duplicate timestamps, future timestamps, and runs of boundary-walk points."""
    n = draw(st.integers(5, 120))
    walk = None
    x = y = 0.0
    t = 0.0
    pts = []
    for _ in range(n):
        kind = draw(st.sampled_from(["walk"] * 8 + ["spike", "gap", "badacc", "same_t", "future"]))
        t += 0 if kind == "same_t" else draw(st.floats(0.5, 10))
        if kind == "gap":
            t += draw(st.floats(60, 7200))
            x += draw(st.floats(-3000, 3000))
        x += draw(st.floats(-15, 15))
        y += draw(st.floats(-15, 15))
        px, py = x, y
        if kind == "spike":
            px += draw(st.floats(-400, 400))
            py += draw(st.floats(-400, 400))
        acc = draw(st.sampled_from([3.0, 5.0, 8.0, 15.0, 25.0, None])) if kind == "badacc" else 5.0
        delay = -3600.0 if kind == "future" else 30.0
        if draw(st.integers(0, 9)) == 0:  # start or stop a walk now and then
            walk = None if walk else uuid.uuid4()
        pts.append(at(px, py, t, acc=acc, received_delay_s=delay, walk_id=walk))
    return pts


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    pts=tracks(),
    n=st.integers(1, 5),
    limit=st.sampled_from([None, 15.0, 40.0, "walk"]),
    data=st.data(),
)
def test_flags_independent_of_arrival_order_and_batching(pts, n, limit, data):
    s = QualitySettings(max_spike_run=n)
    if limit == "walk":  # walk points get the walk limit (D9), others the default
        limit_fn = lambda p: 15.0 if p.walk_id else None  # noqa: E731
    else:
        limit_fn = (lambda p: limit) if limit else None
    expected = compute_flags(sorted(pts, key=sort_key), s, limit_fn)

    shuffled = data.draw(st.permutations(pts))
    cuts = sorted(data.draw(st.lists(st.integers(1, len(pts) - 1), max_size=8, unique=True)))
    batches = [shuffled[a:b] for a, b in zip([0, *cuts], [*cuts, len(pts)], strict=True)]

    store = Store()
    for batch in batches:
        store.insert(batch)
        updates = recompute_after_insert(batch, store.before, store.from_, s, limit_fn)
        assert {p.id for p in batch} <= updates.keys()
        store.flags.update(updates)

    assert store.flags == expected


def test_t0_helper_is_utc():
    assert T0.utcoffset() == timedelta(0)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(pts=tracks(), n=st.integers(1, 5), chunk=st.integers(1, 40))
def test_chunked_full_recompute_equals_full(pts, n, chunk):
    from farmtwin.quality.engine import compute_flags_chunked

    s = QualitySettings(max_spike_run=n)
    ordered_pts = sorted(pts, key=sort_key)
    keys = [sort_key(p) for p in ordered_pts]

    def fetch_from(key, count):
        i = 0 if key is None else bisect.bisect_left(keys, key)
        return ordered_pts[i : i + count]

    got = dict(compute_flags_chunked(fetch_from, s, None, chunk=chunk))
    assert got == compute_flags(ordered_pts, s)
