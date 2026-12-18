import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text


def pt(t_s=0.0, lat=30.7333148, lon=76.7794179, **over):
    base = {
        "id": str(uuid.uuid4()),
        "recorded_at": (datetime(2026, 12, 1, 4, 30, tzinfo=UTC) + timedelta(seconds=t_s))
        .isoformat()
        .replace("+00:00", "Z"),
        "lat": lat,
        "lon": lon,
        "accuracy_m": 4.0,
    }
    base.update(over)
    return base


@pytest.fixture
def device(new_device):
    dev, token = new_device()
    return dev, {"Authorization": f"Bearer {token}"}


def post(client, headers, points):
    return client.post("/api/device/points", json={"points": points}, headers=headers)


def count(engine, ids):
    with engine.connect() as c:
        return c.execute(
            text("SELECT count(*) FROM gps_point WHERE id = ANY(:i)"),
            {"i": [uuid.UUID(i) for i in ids]},
        ).scalar_one()


def test_upload_batch(client, device, engine):
    dev, h = device
    pts = [pt(i * 5, lat=30.7333 + i * 1e-5) for i in range(200)]
    r = post(client, h, pts)
    assert r.status_code == 200, r.text
    body = r.json()
    assert sorted(body["accepted"]) == sorted(p["id"] for p in pts)
    assert body["duplicates"] == body["conflicts"] == body["rejected"] == []
    assert body["server_time"].endswith("Z")
    with engine.connect() as c:
        owners = (
            c.execute(
                text("SELECT DISTINCT device_id FROM gps_point WHERE id = ANY(:i)"),
                {"i": [uuid.UUID(p["id"]) for p in pts]},
            )
            .scalars()
            .all()
        )
        flagged = c.execute(
            text("SELECT count(*) FROM point_quality WHERE point_id = ANY(:i)"),
            {"i": [uuid.UUID(p["id"]) for p in pts]},
        ).scalar_one()
    assert owners == [dev.id] and flagged == 200


def test_batch_too_large(client, device, engine):
    _, h = device
    pts = [pt(i) for i in range(501)]
    r = post(client, h, pts)
    assert r.status_code == 413 and r.json()["error"] == "batch_too_large"
    assert count(engine, [p["id"] for p in pts]) == 0


def test_wrong_token_stores_nothing(client, engine):
    p = pt()
    r = post(client, {"Authorization": "Bearer ftd_nope"}, [p])
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"
    assert count(engine, [p["id"]]) == 0


@pytest.mark.parametrize("body", [[], {"pts": []}, {"points": "x"}, {"points": []}])
def test_bad_body(client, device, body):
    _, h = device
    r = client.post("/api/device/points", json=body, headers=h)
    assert r.status_code == 422 and r.json()["error"] in {"invalid_body", "empty_batch"}


def test_mixed_batch(client, device):
    _, h = device
    good = [pt(i) for i in range(9)]
    bad = pt(lat=123.0)
    body = post(client, h, [*good, bad]).json()
    assert len(body["accepted"]) == 9
    assert body["rejected"] == [{"id": bad["id"], "reason": "lat_out_of_range"}]


def test_optional_fields_absent_stored_as_null(client, device, engine):
    _, h = device
    p = {k: v for k, v in pt().items() if k != "accuracy_m"}
    assert post(client, h, [p]).json()["accepted"] == [p["id"]]
    with engine.connect() as c:
        row = c.execute(
            text("SELECT altitude_m, accuracy_m, provider FROM gps_point WHERE id = :i"),
            {"i": uuid.UUID(p["id"])},
        ).one()
    assert tuple(row) == (None, None, None)


def test_same_batch_sent_twice(client, device, engine):
    _, h = device
    pts = [pt(i * 5) for i in range(100)]
    post(client, h, pts)
    body = post(client, h, pts).json()
    assert sorted(body["duplicates"]) == sorted(p["id"] for p in pts)
    assert body["accepted"] == []
    assert count(engine, [p["id"] for p in pts]) == 100


def test_same_id_different_content(client, device, engine):
    _, h = device
    p = pt()
    post(client, h, [p])
    changed = {**p, "lat": p["lat"] + 0.001}
    body = post(client, h, [changed]).json()
    assert body["conflicts"] == [p["id"]]
    with engine.connect() as c:
        lat = c.execute(
            text("SELECT lat FROM gps_point WHERE id = :i"), {"i": uuid.UUID(p["id"])}
        ).scalar_one()
        saved = c.execute(
            text("SELECT payload FROM upload_conflict WHERE point_id = :i"),
            {"i": uuid.UUID(p["id"])},
        ).scalar_one()
    assert lat == p["lat"] and saved["lat"] == changed["lat"]


def test_same_id_from_another_device_is_conflict(client, device, new_device):
    _, h = device
    _, other_token = new_device()
    p = pt()
    post(client, h, [p])
    body = post(client, {"Authorization": f"Bearer {other_token}"}, [p]).json()
    assert body["conflicts"] == [p["id"]]


def test_every_point_accounted_for(client, device):
    _, h = device
    first = pt(0)
    post(client, h, [first])
    batch = [first, {**first, "lat": 1.0}, pt(10), pt(20), pt(lat=500), {"id": "x"}]
    body = post(client, h, batch).json()
    total = sum(len(body[k]) for k in ("accepted", "duplicates", "conflicts", "rejected"))
    assert total == len(batch)


def test_raw_values_round_trip_exactly(client, device, engine):
    _, h = device
    p = pt(
        lat=30.733314812345678,
        lon=76.77941791234567,
        altitude_m=271.123456789,
        speed_mps=1.0000001,
        bearing_deg=359.999999,
        battery_pct=87.5,
        provider="fused",
        recorded_at="2026-12-01T10:00:00.123+05:30",
        extra_field={"a": 1},
    )
    post(client, h, [p])
    with engine.connect() as c:
        row = c.execute(
            text(
                "SELECT lat, lon, altitude_m, speed_mps, bearing_deg, battery_pct, provider, "
                "recorded_at, raw FROM gps_point WHERE id = :i"
            ),
            {"i": uuid.UUID(p["id"])},
        ).one()
    assert row.lat == p["lat"] and row.lon == p["lon"] and row.altitude_m == p["altitude_m"]
    assert row.speed_mps == p["speed_mps"] and row.bearing_deg == p["bearing_deg"]
    assert row.provider == "fused" and row.raw == p
    assert row.recorded_at == datetime(2026, 12, 1, 4, 30, 0, 123000, tzinfo=UTC)


# --- walk_id (change backend-farm-planning, task 2.1) -------------------------------


def test_walk_points_stored_with_walk_id(client, device, engine):
    _, h = device
    walk = str(uuid.uuid4())
    pts = [pt(i * 5, lat=30.7333 + i * 1e-5, walk_id=walk) for i in range(120)]
    assert len(post(client, h, pts).json()["accepted"]) == 120
    with engine.connect() as c:
        stored = (
            c.execute(
                text("SELECT DISTINCT walk_id FROM gps_point WHERE id = ANY(:i)"),
                {"i": [uuid.UUID(p["id"]) for p in pts]},
            )
            .scalars()
            .all()
        )
    assert stored == [uuid.UUID(walk)]


def test_points_without_walk_id_unchanged(client, device, engine):
    _, h = device
    p = pt()
    assert post(client, h, [p]).json()["accepted"] == [p["id"]]
    with engine.connect() as c:
        row = c.execute(
            text("SELECT walk_id, raw FROM gps_point WHERE id = :i"), {"i": uuid.UUID(p["id"])}
        ).one()
    assert row.walk_id is None and row.raw == p and "walk_id" not in row.raw


@pytest.mark.parametrize("bad", ["abc", 12, {"id": "x"}])
def test_bad_walk_id_rejected_per_point(client, device, bad):
    _, h = device
    good = [pt(i) for i in range(9)]
    wrong = pt(walk_id=bad)
    body = post(client, h, [*good, wrong]).json()
    assert len(body["accepted"]) == 9
    assert body["rejected"] == [{"id": wrong["id"], "reason": "walk_id_invalid"}]


def test_same_id_different_walk_is_conflict(client, device):
    _, h = device
    p = pt(walk_id=str(uuid.uuid4()))
    post(client, h, [p])
    body = post(client, h, [{**p, "walk_id": str(uuid.uuid4())}]).json()
    assert body["conflicts"] == [p["id"]]
