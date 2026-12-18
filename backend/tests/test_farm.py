"""Task 4.1: the farm and its boundary versions (spec farm-boundary).

The farm is a single row, so these tests get their own freshly migrated schema."""

import uuid

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from farmtwin.api.main import create_app
from farmtwin.db.engine import make_engine
from farmtwin.services import devices

from .conftest import BACKEND_DIR
from .planning_helpers import insert_walk, new_site, rect


@pytest.fixture(scope="module")
def fresh(db_url, app_settings):
    schema = "test_farm_" + uuid.uuid4().hex[:10]
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["url"] = db_url
    cfg.attributes["schema"] = schema
    command.upgrade(cfg, "head")
    eng = make_engine(db_url, schema=schema)
    with eng.begin() as conn:
        dev, _ = devices.register(conn, "farm-test-phone")
    app = create_app(settings=app_settings, engine=eng, listen_for_notifications=False)
    with TestClient(app) as client:
        yield client, eng, dev.id
    eng.dispose()
    cleanup = make_engine(db_url)
    with cleanup.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
    cleanup.dispose()


def test_farm_lifecycle(fresh, admin_headers):
    client, eng, dev_id = fresh
    site = new_site()

    def walk(size):
        with eng.begin() as conn:
            return str(insert_walk(conn, dev_id, site, rect(0, 0, size, size)))

    # nothing yet
    r = client.get("/api/farm", headers=admin_headers)
    assert r.status_code == 404 and r.json()["error"] == "farm_not_found"
    plan = {"id": str(uuid.uuid4()), "agricultural_year": "2026-27", "season_type": "rabi",
            "name": "Rabi wheat"}  # fmt: skip
    r = client.post("/api/plans", json=plan, headers=admin_headers)
    assert r.status_code == 409 and r.json()["error"] == "no_farm_boundary"
    r = client.post(
        "/api/farm/boundaries", json={"id": str(uuid.uuid4()), "walk_id": walk(100)},
        headers=admin_headers,
    )  # fmt: skip
    assert r.status_code == 409 and r.json()["error"] == "no_farm"

    # create the farm
    r = client.put("/api/farm", json={"name": "Home farm"}, headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Home farm" and body["timezone"] == "Asia/Kolkata"
    assert body["boundary"] is None
    r = client.put("/api/farm", json={"name": "x", "timezone": "Mars/Base"}, headers=admin_headers)
    assert r.status_code == 422 and r.json()["error"] == "invalid_timezone"

    # unfinished walk
    r = client.post(
        "/api/farm/boundaries",
        json={"id": str(uuid.uuid4()), "walk_id": str(uuid.uuid4())},
        headers=admin_headers,
    )
    assert r.status_code == 409 and r.json()["error"] == "walk_not_finished"

    # three walks: versions 1, 2, 3
    ids = []
    for size in (100, 110, 120):
        bid = str(uuid.uuid4())
        w = walk(size)
        r = client.post(
            "/api/farm/boundaries", json={"id": bid, "walk_id": w}, headers=admin_headers
        )
        assert r.status_code == 201, r.text
        ids.append((bid, w, r.json()))
    assert [v[2]["version"] for v in ids] == [1, 2, 3]

    # retry of version 2: same answer, no new version; same id, other walk: conflict
    bid, w, v2 = ids[1]
    r = client.post("/api/farm/boundaries", json={"id": bid, "walk_id": w}, headers=admin_headers)
    assert r.status_code == 200 and r.json() == v2
    r = client.post(
        "/api/farm/boundaries", json={"id": bid, "walk_id": walk(130)}, headers=admin_headers
    )
    assert r.status_code == 409 and r.json()["error"] == "id_conflict"

    listed = client.get("/api/farm/boundaries", headers=admin_headers).json()["boundaries"]
    assert [b["version"] for b in listed] == [3, 2, 1]
    assert listed[2] == ids[0][2]  # version 1 unchanged
    assert listed[0]["area"]["m2"] == pytest.approx(120 * 120, rel=1e-3)
    assert listed[0]["created_at"].endswith("Z")

    farm = client.get("/api/farm", headers=admin_headers).json()
    assert farm["boundary"]["version"] == 3

    # a plan now records the current version
    r = client.post("/api/plans", json=plan, headers=admin_headers)
    assert r.status_code == 201 and r.json()["farm_boundary_version"] == 3


def test_farm_needs_admin_token(fresh, new_device):
    client, _, _ = fresh
    r = client.get("/api/farm", headers={"Authorization": "Bearer ftd_nope"})
    assert r.status_code == 401
