"""Tasks 5.1 and 5.2: sections and their geometry rules (spec field-sections)."""

import uuid

import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from farmtwin.cli import app as cli_app

from .planning_helpers import farm_with_boundary, new_plan, new_site, rect, walk_finished

runner = CliRunner()


class Farm:
    def __init__(self, client, headers, engine, device_id, site):
        self.client, self.h, self.engine, self.device_id, self.site = (
            client, headers, engine, device_id, site,
        )  # fmt: skip

    def walk(self, ring) -> str:
        return str(walk_finished(self.engine, self.device_id, self.site, ring))

    def plan(self, **over) -> str:
        return new_plan(self.client, self.h, **over)["id"]

    def add(self, plan_id, ring=None, *, walk=None, sid=None, crop="wheat",
            purpose="cash_crop", name=None):  # fmt: skip
        body = {
            "id": sid or str(uuid.uuid4()),
            "name": name,
            "crop": crop,
            "purpose": purpose,
            "walk_id": walk or self.walk(ring),
        }
        return self.client.post(f"/api/plans/{plan_id}/sections", json=body, headers=self.h)


@pytest.fixture
def farm(client, admin_headers, engine, new_device):
    dev, _ = new_device()
    site = new_site()
    farm_with_boundary(client, admin_headers, engine, dev.id, site, rect(0, 0, 300, 300))
    return Farm(client, admin_headers, engine, dev.id, site)


@pytest.fixture
def tolerance(engine):
    with engine.connect() as conn:
        before = conn.execute(text("SELECT section_tolerance_m FROM settings")).scalar_one()

    def set_(value):
        r = runner.invoke(
            cli_app, ["settings", "set", "--section-tolerance-m", str(value)],
            obj={"engine": engine},
        )  # fmt: skip
        assert r.exit_code == 0, r.output

    set_(0.5)
    yield set_
    set_(before)


def stored_as_walked(engine, section_id) -> bool:
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT ST_AsBinary(b.geog) = ST_AsBinary(w.polygon) FROM section s "
                "JOIN section_boundary b ON b.id = s.current_boundary_id "
                "JOIN walk w ON w.id = b.walk_id WHERE s.id = :s"
            ),
            {"s": uuid.UUID(section_id)},
        ).scalar_one()


# --- 5.1 add, edit, re-walk, remove -------------------------------------------------


def test_add_wheat_section(farm, engine):
    plan = farm.plan()
    sid = str(uuid.uuid4())
    w = farm.walk(rect(0, 0, 100, 150))
    r = farm.add(plan, walk=w, sid=sid, name="North", crop="wheat")
    assert r.status_code == 201, r.text
    s = r.json()
    assert (s["name"], s["crop"], s["purpose"]) == ("North", "wheat", "cash_crop")
    assert s["boundary"]["walk_id"] == w
    assert s["area"]["m2"] == pytest.approx(15_000, rel=1e-3)
    assert s["share_of_farm_pct"] == pytest.approx(100 * 15_000 / 90_000, rel=1e-3)
    assert s["current_status"] is None
    assert stored_as_walked(engine, sid)

    again = farm.add(plan, walk=w, sid=sid, name="North", crop="wheat")
    assert again.status_code == 200 and again.json() == s
    r = farm.add(plan, walk=w, sid=sid, name="North", crop="rice")
    assert r.status_code == 409 and r.json()["error"] == "id_conflict"


def test_invalid_purpose(farm):
    r = farm.add(farm.plan(), rect(0, 0, 50, 50), purpose="orchard")
    assert r.status_code == 422 and r.json()["error"] == "invalid_purpose"


def test_unfinished_walk(farm):
    r = farm.add(farm.plan(), walk=str(uuid.uuid4()))
    assert r.status_code == 409 and r.json()["error"] == "walk_not_finished"


def test_unknown_plan(farm):
    r = farm.add(str(uuid.uuid4()), rect(0, 0, 50, 50))
    assert r.status_code == 404 and r.json()["error"] == "plan_not_found"


def test_device_token_refused(farm, new_device):
    _, token = new_device()
    farm.h = {"Authorization": f"Bearer {token}"}
    assert farm.add(str(uuid.uuid4()), rect(0, 0, 50, 50)).status_code == 401


def test_patch_section(farm):
    s = farm.add(farm.plan(), rect(0, 0, 50, 50)).json()
    url = f"/api/sections/{s['id']}"
    r = farm.client.patch(url, json={"crop": "mustard", "name": "East"}, headers=farm.h)
    assert r.status_code == 200
    assert (r.json()["crop"], r.json()["name"], r.json()["purpose"]) == ("mustard", "East",
                                                                          "cash_crop")  # fmt: skip
    r = farm.client.patch(url, json={"purpose": "orchard"}, headers=farm.h)
    assert r.status_code == 422 and r.json()["error"] == "invalid_purpose"


def test_copy_is_editable(farm):
    src = farm.plan()
    s = farm.add(src, rect(0, 0, 50, 50), crop="wheat").json()
    copy_id = str(uuid.uuid4())
    body = {"id": copy_id, "agricultural_year": "2027-28", "season_type": "rabi", "name": "c"}
    assert farm.client.post(f"/api/plans/{src}/copy", json=body, headers=farm.h).status_code == 201
    copied = str(uuid.uuid5(uuid.UUID(copy_id), s["id"]))
    r = farm.client.patch(f"/api/sections/{copied}", json={"crop": "potato"}, headers=farm.h)
    assert r.json()["crop"] == "potato"
    assert farm.client.get(f"/api/sections/{s['id']}", headers=farm.h).json()["crop"] == "wheat"


def test_rewalk_section(farm, engine):
    s = farm.add(farm.plan(), rect(0, 0, 50, 50)).json()
    bid = str(uuid.uuid4())
    w = farm.walk(rect(0, 0, 60, 50))
    url = f"/api/sections/{s['id']}/boundary"
    r = farm.client.put(url, json={"id": bid, "walk_id": w}, headers=farm.h)
    assert r.status_code == 201, r.text
    assert r.json()["boundary"]["id"] == bid
    assert r.json()["area"]["m2"] == pytest.approx(3_000, rel=1e-3)
    assert stored_as_walked(engine, s["id"])
    again = farm.client.put(url, json={"id": bid, "walk_id": w}, headers=farm.h)
    assert again.status_code == 200 and again.json() == r.json()

    history = farm.client.get(f"/api/sections/{s['id']}/boundaries", headers=farm.h).json()
    hist = history["boundaries"]
    assert [b["id"] for b in hist] == [bid, s["boundary"]["id"]]
    assert [b["current"] for b in hist] == [True, False]
    assert hist[1]["polygon"] == s["boundary"]["polygon"]


def test_removed_section_frees_its_land(farm):
    plan = farm.plan()
    s = farm.add(plan, rect(0, 0, 80, 80)).json()
    assert farm.add(plan, rect(10, 10, 70, 70)).json()["error"] == "section_overlap"
    r = farm.client.post(f"/api/sections/{s['id']}/remove", headers=farm.h)
    assert r.status_code == 200 and r.json()["removed_at"] is not None
    assert farm.add(plan, rect(10, 10, 70, 70)).status_code == 201
    kept = farm.client.get(f"/api/sections/{s['id']}", headers=farm.h)
    assert kept.status_code == 200 and kept.json()["removed_at"] == r.json()["removed_at"]
    r = farm.client.put(
        f"/api/sections/{s['id']}/boundary",
        json={"id": str(uuid.uuid4()), "walk_id": farm.walk(rect(0, 0, 5, 5))},
        headers=farm.h,
    )
    assert r.status_code == 409 and r.json()["error"] == "section_removed"
    plan_view = farm.client.get(f"/api/plans/{plan}", headers=farm.h).json()
    assert len(plan_view["sections"]) == 2


def test_same_land_in_another_plan(farm):
    p, q = farm.plan(), farm.plan()
    assert farm.add(p, rect(0, 0, 100, 100)).status_code == 201
    assert farm.add(q, rect(0, 0, 100, 100)).status_code == 201


def test_overlap_of_150_m2(farm, tolerance):
    plan = farm.plan()
    a = farm.add(plan, rect(0, 0, 100, 100)).json()
    r = farm.add(plan, rect(97, 0, 200, 50))
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "section_overlap"
    assert [o["section_id"] for o in body["overlaps"]] == [a["id"]]
    assert body["overlaps"][0]["overlap_m2"] == pytest.approx(150, rel=1e-3)


# --- 5.2 width tolerance ------------------------------------------------------------


def test_neighbour_walked_slightly_into_section(farm, engine, tolerance):
    plan = farm.plan()
    a = farm.add(plan, rect(0, 0, 100, 100)).json()
    b = farm.add(plan, rect(99.7, 0, 200, 100))
    assert b.status_code == 201, b.text
    assert stored_as_walked(engine, a["id"]) and stored_as_walked(engine, b.json()["id"])


def test_shared_bund_walked_metres_apart(farm, tolerance):
    plan = farm.plan()
    a = farm.add(plan, rect(0, 0, 100, 100)).json()
    r = farm.add(plan, rect(97.5, 0, 200, 100))
    assert r.status_code == 422 and r.json()["error"] == "section_overlap"
    assert r.json()["overlaps"] == [
        {"section_id": a["id"], "overlap_m2": pytest.approx(250, rel=1e-3)}
    ]


def test_long_thin_strip_accepted(farm, tolerance):
    plan = farm.plan()
    farm.add(plan, rect(0, 0, 100, 200))
    assert farm.add(plan, rect(99.7, 0, 200, 200)).status_code == 201  # 200 m x 0.3 m, 60 m2


def test_short_deep_overlap_rejected(farm, tolerance):
    plan = farm.plan()
    farm.add(plan, rect(0, 0, 100, 200))
    # a 3 m long, 2 m deep bite into the western neighbour: only 6 m2
    bite = [(100, 0), (200, 0), (200, 200), (100, 200), (100, 50), (98, 50), (98, 47), (100, 47)]
    r = farm.add(plan, bite)
    assert r.status_code == 422 and r.json()["error"] == "section_overlap"
    assert r.json()["overlaps"][0]["overlap_m2"] == pytest.approx(6, rel=1e-3)


def test_walk_strays_outside_the_farm(farm, tolerance):
    r = farm.add(farm.plan(), rect(250, 0, 320, 100))
    assert r.status_code == 422 and r.json()["error"] == "section_outside_farm"
    assert r.json()["area_outside_m2"] == pytest.approx(2_000, rel=1e-3)


def test_slightly_outside_the_farm_accepted(farm, tolerance):
    assert farm.add(farm.plan(), rect(250, 0, 300.3, 100)).status_code == 201


def test_raising_the_tolerance_changes_the_outcome(farm, tolerance):
    plan = farm.plan()
    farm.add(plan, rect(0, 0, 100, 100))
    w = farm.walk(rect(97.5, 0, 200, 100))
    assert farm.add(plan, walk=w).status_code == 422
    tolerance(6)
    assert farm.add(plan, walk=w).status_code == 201
