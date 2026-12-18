"""Task 2.2: walk points are checked against the walk speed limit (gps-quality delta)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from farmtwin.cli import app as cli_app
from farmtwin.services import machines

runner = CliRunner()
T0 = datetime(2026, 12, 3, 4, 0, tzinfo=UTC)
_M_PER_DEG_LAT = 110_860.0  # near 30.7 N; exactness doesn't matter for these speeds


def walk_track(walk_id: str | None):
    """A walker at 5 km/h going north, one point every 5 s, accuracy 3 m. Point 10
    jumps 40 m sideways and the next one is back on the line: about 24 km/h after the
    accuracy allowance, so under a 40 km/h tractor limit but over 15 km/h."""
    pts = []
    for i in range(20):
        y = i * 5 * 5 / 3.6
        x = 40.0 if i == 10 else 0.0
        p = {
            "id": str(uuid.uuid4()),
            "recorded_at": (T0 + timedelta(seconds=5 * i)).isoformat(),
            "lat": 30.7 + y / _M_PER_DEG_LAT,
            "lon": 76.7 + x / 95_700.0,
            "accuracy_m": 3.0,
        }
        if walk_id:
            p["walk_id"] = walk_id
        pts.append(p)
    return pts


@pytest.fixture
def tractor_device(engine, new_device):
    """A device assigned to a 40 km/h tractor since before the walk."""
    dev, token = new_device()
    with engine.begin() as conn:
        m = machines.create(conn, f"tractor-{uuid.uuid4().hex[:8]}", "tractor", 40.0)
        machines.assign(conn, str(dev.id), str(m.id), T0 - timedelta(days=1), None)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def restore_walk_limit(engine):
    with engine.connect() as conn:
        before = conn.execute(text("SELECT walk_speed_limit_kmh FROM settings")).scalar_one()
    yield
    with engine.begin() as conn:
        conn.execute(text("UPDATE settings SET walk_speed_limit_kmh = :v"), {"v": before})


def flags(engine, pid: str) -> set[str]:
    with engine.connect() as conn:
        return set(
            conn.execute(
                text("SELECT flags FROM point_quality WHERE point_id = :i"), {"i": uuid.UUID(pid)}
            ).scalar_one()
        )


def upload(client, headers, pts):
    r = client.post("/api/device/points", json={"points": pts}, headers=headers)
    assert r.status_code == 200 and len(r.json()["accepted"]) == len(pts), r.text


def test_spike_during_walk_flagged_on_fast_machine(client, engine, tractor_device):
    pts = walk_track(str(uuid.uuid4()))
    upload(client, tractor_device, pts)
    assert flags(engine, pts[10]["id"]) == {"impossible_jump"}
    assert all(not flags(engine, p["id"]) for i, p in enumerate(pts) if i != 10)


def test_same_track_without_walk_uses_machine_limit(client, engine, tractor_device):
    pts = walk_track(None)
    upload(client, tractor_device, pts)
    assert not flags(engine, pts[10]["id"])


def test_changing_walk_limit_recomputes_walk_flags(
    client, engine, tractor_device, restore_walk_limit
):
    pts = walk_track(str(uuid.uuid4()))
    upload(client, tractor_device, pts)
    assert flags(engine, pts[10]["id"]) == {"impossible_jump"}

    r = runner.invoke(
        cli_app, ["settings", "set", "--walk-speed-limit-kmh", "30"], obj={"engine": engine}
    )
    assert r.exit_code == 0, r.output
    assert not flags(engine, pts[10]["id"])

    r = runner.invoke(
        cli_app, ["settings", "set", "--walk-speed-limit-kmh", "10"], obj={"engine": engine}
    )
    assert r.exit_code == 0, r.output
    assert flags(engine, pts[10]["id"]) == {"impossible_jump"}
