import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from farmtwin.services import machines

T0 = datetime(2026, 12, 3, 4, 0, tzinfo=UTC)  # 09:30 IST


def z(dt):
    return dt.isoformat().replace("+00:00", "Z")


def pt(t_s, x_m=0.0, acc=4.0, lat=30.7333148):
    return {
        "id": str(uuid.uuid4()),
        "recorded_at": z(T0 + timedelta(seconds=t_s)),
        "lat": lat,
        "lon": 76.7794 + x_m / 95_700.0,
        "accuracy_m": acc,
    }


@pytest.fixture
def device(new_device, client):
    dev, token = new_device()

    def up(points):
        r = client.post(
            "/api/device/points",
            json={"points": points},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        return r.json()

    return dev, up


def hist(client, headers, **params):
    return client.get("/api/history/points", params=params, headers=headers)


def day(**extra):
    return {"from": z(T0 - timedelta(hours=4)), "to": z(T0 + timedelta(hours=20)), **extra}


@pytest.mark.parametrize("sel", [{}, {"device_id": uuid.uuid4(), "machine_id": uuid.uuid4()}])
def test_exactly_one_selector(client, admin_headers, sel):
    r = hist(client, admin_headers, **day(**{k: str(v) for k, v in sel.items()}))
    assert r.status_code == 422 and r.json()["error"] == "one_selector_required"


def test_requires_admin(client, device):
    dev, _ = device
    assert hist(client, {}, **day(device_id=dev.id)).status_code == 401


def test_unknown_device_404(client, admin_headers):
    r = hist(client, admin_headers, **day(device_id=uuid.uuid4()))
    assert r.status_code == 404


def test_range_rules(client, admin_headers, device):
    dev, _ = device
    long = {"from": "2026-11-01T00:00:00Z", "to": "2026-12-03T00:00:00Z"}
    assert hist(client, admin_headers, device_id=dev.id, **long).json()["error"] == "range_too_long"
    naive = {"from": "2026-12-01T00:00:00", "to": "2026-12-02T00:00:00Z"}
    r = hist(client, admin_headers, device_id=dev.id, **naive)
    assert r.json()["error"] == "time_without_timezone"
    assert hist(client, admin_headers, device_id=dev.id, cursor="zzz", **day()).status_code == 422


def test_half_open_range(client, admin_headers, device):
    dev, up = device
    a, b = pt(0), pt(3600, x_m=10)
    up([a, b])
    r = hist(
        client,
        admin_headers,
        device_id=dev.id,
        **{"from": a["recorded_at"], "to": b["recorded_at"]},
    )
    assert [p["id"] for p in r.json()["points"]] == [a["id"]]


def test_point_fields_and_precision(client, admin_headers, device):
    dev, up = device
    p = pt(0)
    up([p])
    got = hist(client, admin_headers, device_id=dev.id, **day()).json()["points"][0]
    assert got["lat"] == 30.7333148
    assert got["recorded_at"] == p["recorded_at"] and got["received_at"].endswith("Z")
    assert got["machine_id"] is None and got["flags"] == [] and got["segment_start"] is True
    assert set(got) >= {"id", "device_id", "altitude_m", "speed_mps", "battery_pct", "provider"}


def test_clean_excludes_flagged(client, admin_headers, device):
    dev, up = device
    pts = [pt(i * 5, x_m=i * 5, acc=50.0 if i % 14 == 3 else 4.0) for i in range(100)]
    up(pts)
    raw = hist(client, admin_headers, device_id=dev.id, **day()).json()["points"]
    clean = hist(client, admin_headers, device_id=dev.id, clean="true", **day()).json()["points"]
    assert len(raw) == 100 and len(clean) == 93
    assert all(not p["flags"] for p in clean)


def test_segment_break_after_lunch(client, admin_headers, device):
    dev, up = device
    morning = [pt(i * 5, x_m=i * 5) for i in range(10)]
    after_lunch = [pt(45 * 60 + 45 + i * 5, x_m=50 + i * 5) for i in range(10)]
    up(morning + after_lunch)
    points = hist(client, admin_headers, device_id=dev.id, **day()).json()["points"]
    starts = [p["id"] for p in points if p["segment_start"]]
    assert starts == [morning[0]["id"], after_lunch[0]["id"]]


def test_machine_history_only_while_assigned(client, admin_headers, device, engine):
    dev, up = device
    noon = T0 + timedelta(hours=3)
    with engine.begin() as conn:
        a = machines.create(conn, f"Tractor A {uuid.uuid4().hex[:6]}", "tractor", None)
        b = machines.create(conn, f"Cultivator B {uuid.uuid4().hex[:6]}", "cultivator", None)
        machines.assign(conn, dev.name, a.name, T0 - timedelta(hours=1), noon)
        machines.assign(conn, dev.name, b.name, noon)
    morning = [pt(i * 60, x_m=i * 20) for i in range(5)]
    afternoon = [pt(4 * 3600 + i * 60, x_m=100 + i * 20) for i in range(5)]
    up(morning + afternoon)
    got = hist(client, admin_headers, machine_id=a.id, **day()).json()["points"]
    assert [p["id"] for p in got] == [p["id"] for p in morning]
    assert all(p["machine_id"] == str(a.id) for p in got)


def _bulk_insert(engine, device_id, n, start):
    """Fast server-side insert of n points 1 s apart (no quality rows = clean)."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO gps_point (id, device_id, recorded_at, lat, lon, accuracy_m, raw) "
                "SELECT gen_random_uuid(), :d, :s + make_interval(secs => g), "
                "30.7333 + g * 1e-6, 76.7794, 4, '{}' FROM generate_series(0, :n - 1) g"
            ),
            {"d": device_id, "s": start, "n": n},
        )


def test_paging_25000_points(client, admin_headers, new_device, engine):
    dev, _ = new_device()
    start = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    _bulk_insert(engine, dev.id, 25_000, start)
    window = {"from": z(start), "to": z(start + timedelta(days=1))}
    ids, cursor, pages = [], None, 0
    while True:
        params = {"device_id": dev.id, "limit": 10_000, **window}
        if cursor:
            params["cursor"] = cursor
        body = hist(client, admin_headers, **params).json()
        pages += 1
        ids += [p["id"] for p in body["points"]]
        times = [p["recorded_at"] for p in body["points"]]
        assert times == sorted(times)
        if pages == 1:  # points arriving between pages must not break paging
            _bulk_insert(engine, dev.id, 50, start + timedelta(hours=20))
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert pages == 3
    assert len(ids) == len(set(ids)) == 25_050
    with engine.connect() as conn:
        first = conn.execute(
            text("SELECT count(*) FROM gps_point WHERE device_id = :d AND recorded_at < :t"),
            {"d": dev.id, "t": start + timedelta(hours=20)},
        ).scalar_one()
    assert first == 25_000


def test_devices_and_latest(client, admin_headers, device):
    dev, up = device
    good = pt(0)
    last_bad = pt(10, x_m=3, acc=80.0)
    up([good, last_bad])
    devs = client.get("/api/devices", headers=admin_headers).json()["devices"]
    mine = next(d for d in devs if d["id"] == str(dev.id))
    assert mine["status"] == "active" and mine["last_recorded_at"] == last_bad["recorded_at"]
    assert mine["last_received_at"].endswith("Z")
    latest = client.get("/api/latest", headers=admin_headers).json()["latest"]
    mine = [p for p in latest if p["device_id"] == str(dev.id)]
    assert len(mine) == 1 and mine[0]["id"] == good["id"]  # latest *clean* point
    assert "current_machine_id" in mine[0]
