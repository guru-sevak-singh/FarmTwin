"""Task 5.3: property tests of the section geometry rules on real PostGIS (design D4).

Each example runs in its own transaction, rolled back at the end, and calls the
section service directly (the API layer around it is tested in test_sections.py).
Shapes are drawn in UTM metres, the frame the checks run in, so offsets are exact.

Marked slow: each example makes ~60-100 queries, which takes about 20 minutes over the
network to Neon but seconds against CI's local PostGIS, where a separate CI step runs
them on every pull request.
"""

import uuid

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy import text

from farmtwin.services import sections
from farmtwin.services.errors import ServiceError

from .planning_helpers import insert_walk, new_site, rect

TOL = 0.5
JITTER = 0.2  # each vertex moves up to this far: neighbours overlap at most 0.4 m < TOL

pytestmark = [pytest.mark.db, pytest.mark.slow]


@pytest.fixture(scope="module")
def device_id(engine):
    from farmtwin.services import devices

    with engine.begin() as conn:
        dev, _ = devices.register(conn, f"prop-{uuid.uuid4().hex[:8]}")
    return dev.id


@st.composite
def grids(draw):
    cols, rows = draw(st.integers(1, 3)), draw(st.integers(1, 2))
    w, h = draw(st.floats(15, 80)), draw(st.floats(15, 80))
    jitter = st.floats(-JITTER, JITTER)
    # One jittered point per grid corner, shared by the cells that meet there would
    # give exact edges; instead every cell jitters its own corners independently.
    cells = []
    for c in range(cols):
        for r in range(rows):
            corners = [(c * w, r * h), ((c + 1) * w, r * h), ((c + 1) * w, (r + 1) * h),
                       (c * w, (r + 1) * h)]  # fmt: skip
            cells.append([(x + draw(jitter), y + draw(jitter)) for x, y in corners])
    return cols * w, rows * h, cells


def _setup(conn, device_id, site, width, height):
    """A farm boundary and a plan inside the example's transaction."""
    farm_id = conn.execute(text("SELECT id FROM farm ORDER BY created_at, id LIMIT 1")).scalar()
    if farm_id is None:
        farm_id = conn.execute(
            text("INSERT INTO farm (name) VALUES ('prop') RETURNING id")
        ).scalar_one()
    fb = uuid.uuid4()
    w = insert_walk(conn, device_id, site, rect(0, 0, width, height))
    conn.execute(
        text(
            "INSERT INTO farm_boundary (id, farm_id, version, walk_id, geog, area_m2) "
            "SELECT :id, :f, 100000 + (random() * 1e9)::int, w.id, w.polygon, w.area_m2 "
            "FROM walk w WHERE w.id = :w"
        ),
        {"id": fb, "f": farm_id, "w": w},
    )
    plan = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO season_plan (id, farm_id, farm_boundary_id, agricultural_year, "
            "season_type, name) VALUES (:id, :f, :fb, '2026-27', 'rabi', 'prop')"
        ),
        {"id": plan, "f": farm_id, "fb": fb},
    )
    conn.execute(text("UPDATE settings SET section_tolerance_m = :t"), {"t": TOL})
    return plan


def _add(conn, device_id, site, plan, ring):
    w = insert_walk(conn, device_id, site, ring)
    sid = uuid.uuid4()
    sections.add(conn, plan, sid, None, "wheat", "cash_crop", w)
    same = conn.execute(
        text(
            "SELECT ST_AsBinary(b.geog) = ST_AsBinary(w.polygon) FROM section s "
            "JOIN section_boundary b ON b.id = s.current_boundary_id "
            "JOIN walk w ON w.id = b.walk_id WHERE s.id = :s"
        ),
        {"s": sid},
    ).scalar_one()
    assert same, "stored boundary differs from its walk polygon"
    return sid


SITE = new_site()
_settings = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)


@_settings
@given(grid=grids())
def test_neighbours_within_tolerance_all_accepted(engine, device_id, grid):
    width, height, cells = grid
    with engine.connect() as conn, conn.begin() as tx:
        plan = _setup(conn, device_id, SITE, width, height)
        for ring in cells:
            _add(conn, device_id, SITE, plan, ring)  # raises if refused
        tx.rollback()


@_settings
@given(grid=grids(), data=st.data())
def test_overlap_deeper_than_tolerance_always_rejected(engine, device_id, grid, data):
    width, height, cells = grid
    target = data.draw(st.integers(0, len(cells) - 1))
    xs = [x for x, _ in cells[target]]
    ys = [y for _, y in cells[target]]
    # inside the target cell, clear of its jittered edges by more than the jitter
    x0, x1 = max(xs[0], xs[3]) + 1, min(xs[1], xs[2]) - 1
    y0, y1 = max(ys[0], ys[1]) + 1, min(ys[2], ys[3]) - 1
    dx = data.draw(st.floats(TOL + 0.1, x1 - x0))
    dy = data.draw(st.floats(TOL + 0.1, y1 - y0))
    ox = data.draw(st.floats(x0, x1 - dx))
    oy = data.draw(st.floats(y0, y1 - dy))
    with engine.connect() as conn, conn.begin() as tx:
        plan = _setup(conn, device_id, SITE, width, height)
        ids = [_add(conn, device_id, SITE, plan, ring) for ring in cells]
        w = insert_walk(conn, device_id, SITE, rect(ox, oy, ox + dx, oy + dy))
        with pytest.raises(ServiceError) as err:
            sections.add(conn, plan, uuid.uuid4(), None, "x", "other", w)
        assert err.value.code == "section_overlap"
        assert str(ids[target]) in {o["section_id"] for o in err.value.details["overlaps"]}
        tx.rollback()
