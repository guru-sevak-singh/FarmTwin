"""Task 4.3: a phone offline for 2 days syncs 30,000 points in shuffled, partly
repeated batches. Exactly 30,000 rows, no duplicates, recorded_at order, and quality
flags equal to one full computation over the device."""

import math
import random
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from farmtwin.quality.engine import QPoint, compute_flags
from farmtwin.services.quality import load_settings

N_POINTS = 30_000
BATCH = 500


def make_track(rng: random.Random):
    """2 days at ~5.76 s per point: tractor work with turns, a few GPS spikes and
    low-accuracy fixes, and quiet periods."""
    t0 = datetime(2026, 11, 28, 1, 0, tzinfo=UTC)
    lat0, lon0 = 30.7333, 76.7794
    m_lat = 110_860.0
    m_lon = m_lat * math.cos(math.radians(lat0))
    x = y = 0.0
    heading = 0.0
    pts = []
    for i in range(N_POINTS):
        t = t0 + timedelta(seconds=i * 5.76)
        heading += rng.uniform(-0.2, 0.2)
        x += 2.0 * 5.76 * math.cos(heading)
        y += 2.0 * 5.76 * math.sin(heading)
        px, py, acc = x, y, rng.uniform(2.5, 8.0)
        roll = rng.random()
        if roll < 0.004:
            px += rng.choice([-1, 1]) * rng.uniform(150, 600)  # spike
        elif roll < 0.01:
            acc = rng.uniform(25, 60)  # poor fix
        pts.append(
            {
                "id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                "recorded_at": t.isoformat().replace("+00:00", "Z"),
                "lat": lat0 + py / m_lat,
                "lon": lon0 + px / m_lon,
                "accuracy_m": acc,
                "speed_mps": 2.0,
                "battery_pct": 80.0,
            }
        )
    return pts


@pytest.mark.slow
def test_two_days_offline_sync(client, new_device, engine):
    rng = random.Random(20261213)
    dev, token = new_device()
    h = {"Authorization": f"Bearer {token}"}
    pts = make_track(rng)

    # Phone sends batches in recorded order but retries some (lost responses) and,
    # after a crash, re-sends a few older batches out of order.
    batches = [pts[i : i + BATCH] for i in range(0, N_POINTS, BATCH)]
    plan = list(range(len(batches)))
    rng.shuffle(plan)
    plan += rng.sample(range(len(batches)), 15)  # repeats
    accepted, duplicates = 0, 0
    for b in plan:
        r = client.post("/api/device/points", json={"points": batches[b]}, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert not body["conflicts"] and not body["rejected"]
        accepted += len(body["accepted"])
        duplicates += len(body["duplicates"])
    assert accepted == N_POINTS
    assert duplicates == 15 * BATCH

    with engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT p.id, p.recorded_at, p.received_at, p.lat, p.lon, p.accuracy_m, q.flags "
                "FROM gps_point p JOIN point_quality q ON q.point_id = p.id "
                "WHERE p.device_id = :d ORDER BY p.recorded_at, p.id"
            ),
            {"d": dev.id},
        ).all()
        settings = load_settings(c).quality
    assert len(rows) == N_POINTS
    assert len({r.id for r in rows}) == N_POINTS
    expected_order = sorted(pts, key=lambda p: p["recorded_at"])
    assert [str(r.id) for r in rows] == [p["id"] for p in expected_order]

    qpoints = [QPoint(r.id, r.recorded_at, r.received_at, r.lat, r.lon, r.accuracy_m) for r in rows]
    expected = compute_flags(qpoints, settings)
    stored = {r.id: frozenset(r.flags) for r in rows}
    assert stored == expected
    flagged = sum(1 for f in stored.values() if f)
    assert 150 < flagged < 600  # the injected spikes and poor fixes were caught
