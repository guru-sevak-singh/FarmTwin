"""Task 5.3: windowed recompute on upload is covered by the offline-sync test; here:
full recompute when settings, machine speed or assignments change."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from farmtwin.cli import app as cli_app
from farmtwin.services.quality import NOTIFY_CHANNEL

runner = CliRunner()
T0 = datetime(2026, 12, 2, 4, 0, tzinfo=UTC)


@pytest.fixture
def cli(engine):
    def invoke(*args):
        r = runner.invoke(cli_app, list(args), obj={"engine": engine})
        assert r.exit_code == 0, r.output
        return r.output

    return invoke


def upload(client, token, points):
    r = client.post(
        "/api/device/points", json={"points": points}, headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 200, r.text
    return r.json()


def point(t_s, x_m, acc=0.0):
    lat0, lon0 = 30.7333, 76.7794
    return {
        "id": str(uuid.uuid4()),
        "recorded_at": (T0 + timedelta(seconds=t_s)).isoformat(),
        "lat": lat0,
        "lon": lon0 + x_m / 95_700.0,  # ~95.7 km per degree of longitude here
        "accuracy_m": acc,
    }


def flags(engine, ids):
    with engine.connect() as c:
        rows = c.execute(
            text("SELECT point_id, flags FROM point_quality WHERE point_id = ANY(:i)"),
            {"i": [uuid.UUID(i) for i in ids]},
        ).all()
    return {str(r[0]): set(r[1]) for r in rows}


def out_and_back(v_kmh=35.0):
    d = v_kmh / 3.6 * 10
    return [point(0, 0), point(10, d), point(20, 0)]


def test_settings_show(cli):
    out = cli("settings", "show")
    assert "accuracy_threshold_m" in out and "20" in out


def test_loosen_accuracy_threshold_clears_flags(cli, client, new_device, engine):
    _, token = new_device()
    pts = [point(i * 5, i * 2, acc=25.0) for i in range(50)]
    upload(client, token, pts)
    ids = [p["id"] for p in pts]
    assert all(f == {"low_accuracy"} for f in flags(engine, ids).values())
    with engine.connect() as c:
        before = c.execute(
            text(
                "SELECT id, lat, lon, accuracy_m, received_at, raw FROM gps_point "
                "WHERE id = ANY(:i) ORDER BY id"
            ),
            {"i": [uuid.UUID(i) for i in ids]},
        ).all()
    try:
        out = cli("settings", "set", "--accuracy-threshold-m", "30")
        assert "recomputed" in out
        assert all(f == set() for f in flags(engine, ids).values())
    finally:
        cli("settings", "set", "--accuracy-threshold-m", "20")
    assert all(f == {"low_accuracy"} for f in flags(engine, ids).values())
    with engine.connect() as c:
        after = c.execute(
            text(
                "SELECT id, lat, lon, accuracy_m, received_at, raw FROM gps_point "
                "WHERE id = ANY(:i) ORDER BY id"
            ),
            {"i": [uuid.UUID(i) for i in ids]},
        ).all()
    assert before == after


def test_invalid_setting_rejected(engine):
    r = runner.invoke(cli_app, ["settings", "set", "--max-spike-run", "0"], obj={"engine": engine})
    assert r.exit_code == 1 and "out of range" in r.output


def test_machine_speed_and_assignment_changes_recompute(cli, client, new_device, engine):
    dev, token = new_device()
    pts = out_and_back(35.0)
    upload(client, token, pts)
    mid = pts[1]["id"]
    assert flags(engine, [mid])[mid] == set()  # default limit 40 km/h

    machine = f"Tractor {uuid.uuid4().hex[:6]}"
    cli("machine", "create", machine, "--type", "tractor")
    cli("assign", "start", dev.name, machine, "--from", "2026-12-01T00:00Z")
    assert flags(engine, [mid])[mid] == set()  # machine has no max speed yet

    cli("machine", "set-max-speed", machine, "30")
    assert flags(engine, [mid])[mid] == {"impossible_jump"}

    listing = cli("assign", "list", "--device", dev.name)
    aid = listing.splitlines()[1].split()[0]
    runner.invoke(cli_app, ["assign", "delete", aid, "--yes"], obj={"engine": engine})
    assert flags(engine, [mid])[mid] == set()  # back to the default limit


def test_cli_recompute_notifies_servers(cli, client, new_device, engine, db_url):
    dev, token = new_device()
    pts = out_and_back(35.0)
    upload(client, token, pts)
    machine = f"Tractor {uuid.uuid4().hex[:6]}"
    cli("machine", "create", machine, "--type", "tractor", "--max-speed", "30")
    with psycopg.connect(db_url, autocommit=True) as listener:
        listener.execute(f"LISTEN {NOTIFY_CHANNEL}")
        cli("assign", "start", dev.name, machine, "--from", "2026-12-01T00:00Z")
        payloads = [json.loads(n.payload) for n in listener.notifies(timeout=10, stop_after=1)]
    changed = {p["id"]: p["flags"] for msg in payloads for p in msg["points"]}
    assert changed.get(pts[1]["id"]) == ["impossible_jump"]
