import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from typer.testing import CliRunner

from farmtwin.api.main import create_app
from farmtwin.cli import app as cli_app

from .conftest import ADMIN_TOKEN


@pytest.fixture
def live_app(engine, app_settings):
    return create_app(
        settings=app_settings,
        engine=engine,
        listen_for_notifications=False,
        live_auth_timeout_s=0.5,
        live_ping_interval_s=0.3,
    )


@pytest.fixture
def lc(live_app):
    with TestClient(live_app) as c:
        yield c


def pt(t, x_m=0.0, acc=0.0):
    return {
        "id": str(uuid.uuid4()),
        "recorded_at": t.isoformat().replace("+00:00", "Z"),
        "lat": 30.7333,
        "lon": 76.7794 + x_m / 95_700.0,
        "accuracy_m": acc,
    }


def connect(client, token=ADMIN_TOKEN):
    ws = client.websocket_connect("/api/live")
    s = ws.__enter__()
    s.send_json({"type": "auth", "token": token})
    return ws, s


def next_of(s, kind):
    while True:
        msg = s.receive_json()
        if msg["type"] == kind:
            return msg


def test_valid_auth_then_ready_and_pings(lc):
    ws, s = connect(lc)
    assert s.receive_json() == {"type": "ready"}
    assert s.receive_json() == {"type": "ping"}
    ws.__exit__(None, None, None)


@pytest.mark.parametrize("token", ["fta_wrong", "ftd_device"])
def test_wrong_token_closed_4401(lc, token):
    with lc.websocket_connect("/api/live") as s:
        s.send_json({"type": "auth", "token": token})
        with pytest.raises(WebSocketDisconnect) as e:
            s.receive_json()
    assert e.value.code == 4401


def test_silent_client_closed_4401(lc):
    with lc.websocket_connect("/api/live") as s, pytest.raises(WebSocketDisconnect) as e:
        s.receive_json()
    assert e.value.code == 4401


def test_token_in_url_not_accepted(lc):
    with lc.websocket_connect(f"/api/live?token={ADMIN_TOKEN}") as s:
        with pytest.raises(WebSocketDisconnect) as e:
            s.receive_json()
    assert e.value.code == 4401


def test_live_upload_and_retry(lc, new_device):
    _, token = new_device()
    h = {"Authorization": f"Bearer {token}"}
    ws, s = connect(lc)
    next_of(s, "ready")
    now = datetime.now(UTC)
    pts = [pt(now - timedelta(seconds=s_), x_m=s_) for s_ in (2, 6, 4)]
    t0 = time.monotonic()
    lc.post("/api/device/points", json={"points": pts}, headers=h)
    msg = next_of(s, "points")
    assert time.monotonic() - t0 < 2
    assert [p["id"] for p in msg["points"]] == [pts[1]["id"], pts[2]["id"], pts[0]["id"]]
    assert all(p["backfill"] is False for p in msg["points"])
    # retried batch: nothing new, so no points message (next message is a ping)
    lc.post("/api/device/points", json={"points": pts}, headers=h)
    assert s.receive_json()["type"] == "ping"
    ws.__exit__(None, None, None)


def test_spike_resolved_by_next_point(lc, new_device):
    _, token = new_device()
    h = {"Authorization": f"Bearer {token}"}
    ws, s = connect(lc)
    next_of(s, "ready")
    base = datetime.now(UTC) - timedelta(seconds=60)
    a, b = pt(base), pt(base + timedelta(seconds=5), x_m=300)
    lc.post("/api/device/points", json={"points": [a, b]}, headers=h)
    first = next_of(s, "points")
    assert next(p for p in first["points"] if p["id"] == b["id"])["flags"] == []
    c = pt(base + timedelta(seconds=10), x_m=5)
    lc.post("/api/device/points", json={"points": [c]}, headers=h)
    change = next_of(s, "flags_changed")
    assert {"id": b["id"], "flags": ["impossible_jump"]} in change["points"]
    ws.__exit__(None, None, None)


def test_old_backlog_marked_backfill(lc, new_device):
    _, token = new_device()
    ws, s = connect(lc)
    next_of(s, "ready")
    yesterday = datetime.now(UTC) - timedelta(days=1)
    lc.post(
        "/api/device/points",
        json={"points": [pt(yesterday)]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert next_of(s, "points")["points"][0]["backfill"] is True
    ws.__exit__(None, None, None)


def test_admin_cli_changes_reach_dashboard(engine, app_settings, new_device):
    """flags_changed made by farmtwin-admin travel via NOTIFY to connected clients."""
    app = create_app(
        settings=app_settings, engine=engine, listen_for_notifications=True, live_ping_interval_s=30
    )
    dev, token = new_device()
    with TestClient(app) as c:
        assert app.state.notify_listener.ready.wait(20)
        base = datetime.now(UTC) - timedelta(seconds=60)
        d = 35 / 3.6 * 10
        pts = [pt(base), pt(base + timedelta(seconds=10), x_m=d), pt(base + timedelta(seconds=20))]
        c.post(
            "/api/device/points", json={"points": pts}, headers={"Authorization": f"Bearer {token}"}
        )
        ws, s = connect(c)
        next_of(s, "ready")
        machine = f"Tractor {uuid.uuid4().hex[:6]}"
        runner = CliRunner()
        for args in (
            ["machine", "create", machine, "--type", "tractor", "--max-speed", "30"],
            ["assign", "start", dev.name, machine, "--from", "2026-01-01T00:00Z"],
        ):
            r = runner.invoke(cli_app, args, obj={"engine": engine})
            assert r.exit_code == 0, r.output
        change = next_of(s, "flags_changed")
        assert {"id": pts[1]["id"], "flags": ["impossible_jump"]} in change["points"]
        ws.__exit__(None, None, None)


def test_messages_are_json(lc):
    ws, s = connect(lc)
    assert json.loads(json.dumps(s.receive_json()))["type"] == "ready"
    ws.__exit__(None, None, None)
