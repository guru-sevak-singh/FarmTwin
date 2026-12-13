"""End-to-end check against the deployed server (task 8.3 of backend-tracking-core).

Run it yourself in PowerShell, from the backend folder:

    uv run python scripts/e2e_production.py

It asks for the admin token without echoing it. Then it checks:
- live feed: points from an upload arrive on /api/live (the dashboard channel)
- device auth: a wrong device token gets 401
- idempotency: re-sending the same batch stores nothing twice
- history: the points come back in recorded_at order, assigned to the machine

It uses a throwaway device ("e2e-check …") and machine, both in the database named by
DATABASE_URL in .env (the production branch). Afterwards it revokes the device and
removes the assignment and machine again. The uploaded test points stay, because GPS
points can never be deleted, but they belong to the revoked test device.
"""

import getpass
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from websockets.sync.client import connect

from farmtwin.db.engine import get_engine
from farmtwin.services import devices, machines

BASE = os.environ.get("FARMTWIN_E2E_BASE_URL", "https://farmtwin.onrender.com")
WS = BASE.replace("https://", "wss://").replace("http://", "ws://") + "/api/live"


def call(method, path, token=None, body=None, timeout=120):
    req = urllib.request.Request(BASE + path, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=data, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def check(ok, label):
    print(("PASS  " if ok else "FAIL  ") + label)
    if not ok:
        check.failed = True


check.failed = False


def z(dt):
    return dt.isoformat().replace("+00:00", "Z")


def main() -> int:
    admin = os.environ.get("FARMTWIN_ADMIN_TOKEN") or getpass.getpass(
        "Admin token (fta_..., input hidden): "
    )
    admin = admin.strip()
    if not admin.startswith("fta_"):
        print("That doesn't look like an admin token (it should start with fta_).")
        return 2

    print("Waking the server (the free instance may take up to a minute)...")
    status, body = call("GET", "/health", timeout=180)
    check(status == 200 and body["status"] == "ok", f"/health ({BASE}) ({status})")

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    engine = get_engine()
    start = datetime.now(UTC) - timedelta(minutes=10)
    with engine.begin() as conn:
        device, device_token = devices.register(conn, f"e2e-check {stamp}")
        machine = machines.create(conn, f"E2E tractor {stamp}", "tractor", None)
        assignment = machines.assign(conn, device.name, machine.name, start, None)
    print(f"Registered test device {device.name!r} and machine {machine.name!r}")

    try:
        status, _ = call("GET", "/api/devices", token=admin)
        check(status == 200, f"admin token accepted by the server ({status})")
        if status != 200:
            print("The admin token doesn't match FARMTWIN_ADMIN_TOKEN_SHA256 on Render.")
            return 1

        # 20 points walking north, ~1.4 m/s, 5 s apart, ending a minute ago
        t0 = datetime.now(UTC) - timedelta(seconds=160)
        points = [
            {
                "id": str(uuid.uuid4()),
                "recorded_at": z(t0 + timedelta(seconds=5 * i)),
                "lat": 30.7333 + i * 7 / 111_000,
                "lon": 76.7794,
                "accuracy_m": 4.0,
                "provider": "gps",
            }
            for i in range(20)
        ]
        shuffled = random.sample(points, len(points))  # upload order must not matter

        with connect(WS, open_timeout=60) as ws:
            ws.send(json.dumps({"type": "auth", "token": admin}))
            check(json.loads(ws.recv(timeout=10))["type"] == "ready", "live feed: auth accepted")

            status, _ = call(
                "POST", "/api/device/points", token="ftd_wrong", body={"points": shuffled}
            )
            check(status == 401, f"wrong device token rejected ({status})")

            sent = time.monotonic()
            status, body = call(
                "POST", "/api/device/points", token=device_token, body={"points": shuffled}
            )
            check(
                status == 200 and len(body["accepted"]) == 20,
                f"upload of 20 points accepted ({status})",
            )

            live_ids = []
            while len(live_ids) < 20 and time.monotonic() - sent < 10:
                msg = json.loads(ws.recv(timeout=10))
                if msg["type"] == "points":
                    live_ids += [p["id"] for p in msg["points"]]
            took = time.monotonic() - sent
            check(
                sorted(live_ids) == sorted(p["id"] for p in points),
                f"live feed delivered all 20 points ({took:.1f} s after upload)",
            )

        status, body = call(
            "POST", "/api/device/points", token=device_token, body={"points": shuffled}
        )
        check(
            status == 200 and len(body["duplicates"]) == 20 and not body["accepted"],
            "re-sent batch stored nothing twice",
        )

        q = (
            f"/api/history/points?device_id={device.id}"
            f"&from={z(start)}&to={z(datetime.now(UTC) + timedelta(minutes=1))}"
        )
        status, body = call("GET", q, token=admin)
        got = body.get("points", []) if status == 200 else []
        check(
            [p["id"] for p in got] == [p["id"] for p in points],
            f"history returns the 20 points in recorded_at order ({status})",
        )
        check(
            all(p["machine_id"] == str(machine.id) for p in got),
            "history attributes the points to the assigned tractor",
        )
        check(got and got[0]["lat"] == points[0]["lat"], "coordinates kept at full precision")
    finally:
        with engine.begin() as conn:
            devices.revoke(conn, device.name)
            machines.delete(conn, assignment.id)
            conn.execute(text("DELETE FROM machine WHERE id = :m"), {"m": machine.id})
        print(f"Cleaned up: device {device.name!r} revoked, test machine removed.")

    print("\nALL CHECKS PASSED" if not check.failed else "\nSOME CHECKS FAILED")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
