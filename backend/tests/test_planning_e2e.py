"""Task 8.2: farm planning end to end, through the API only, with walks recorded as
real GPS points: walk the farm, plan, add 3 neighbouring sections whose shared edges
differ by under 0.5 m, copy the plan, add status events, and locate points."""

import uuid
from datetime import timedelta

import pytest

from .planning_helpers import WALK_T0, finish, new_site, rect, upload, walk_points

PATH_M = 4.0  # a farm path along the north edge, in no section


def test_planning_end_to_end(client, admin_headers, new_device):
    _, token = new_device()
    phone = {"Authorization": f"Bearer {token}"}
    admin = admin_headers
    site = new_site()
    t0 = [WALK_T0]

    def walk(ring) -> str:
        """Record a walk on the phone, sync it, finish it."""
        w = str(uuid.uuid4())
        pts = walk_points(site, ring, w, t0=t0[0])
        t0[0] += timedelta(hours=1)
        upload(client, phone, pts)
        r = finish(client, phone, w, len(pts))
        assert r.status_code == 200, r.text
        assert r.json()["points"]["flagged"] == 0
        return w

    # 1. walk the farm: 300 m x 200 m
    assert client.put("/api/farm", json={"name": "E2E farm"}, headers=admin).status_code == 200
    r = client.post(
        "/api/farm/boundaries",
        json={"id": str(uuid.uuid4()), "walk_id": walk(rect(0, 0, 300, 200))},
        headers=admin,
    )
    assert r.status_code == 201, r.text
    farm_m2 = r.json()["area"]["m2"]
    assert farm_m2 == pytest.approx(60_000, rel=1e-3)

    # 2. a plan
    plan = str(uuid.uuid4())
    body = {
        "id": plan,
        "agricultural_year": "2026-27",
        "season_type": "rabi",
        "name": "Rabi 2026-27",
        "start_date": "2026-11-01",
        "end_date": "2027-04-30",
    }
    assert client.post("/api/plans", json=body, headers=admin).status_code == 201

    # 3. three neighbours: B overlaps A by 0.2 m, C leaves a 0.3 m gap to B
    top = 200 - PATH_M
    rings = {
        "A": rect(0, 0, 100, top),
        "B": rect(99.8, 0, 200, top),
        "C": rect(200.3, 0, 300, top),
    }
    crops = {
        "A": ("wheat", "cash_crop"),
        "B": ("berseem", "animal_fodder"),
        "C": ("vegetables", "household_vegetables"),
    }
    ids = {}
    for name, ring in rings.items():
        sid = str(uuid.uuid4())
        crop, purpose = crops[name]
        r = client.post(
            f"/api/plans/{plan}/sections",
            json={"id": sid, "name": name, "crop": crop, "purpose": purpose, "walk_id": walk(ring)},
            headers=admin,
        )
        assert r.status_code == 201, r.text
        ids[name] = sid

    view = client.get(f"/api/plans/{plan}", headers=admin).json()
    total = sum(s["area"]["m2"] for s in view["sections"])
    path_m2 = farm_m2 * (300 * PATH_M) / (300 * 200)
    assert total == pytest.approx(farm_m2 - path_m2, rel=0.005)
    assert sum(s["share_of_farm_pct"] for s in view["sections"]) == pytest.approx(
        100 * (1 - PATH_M / 200), abs=0.5
    )

    # 4. status events
    def event(sid, status, when):
        r = client.post(
            f"/api/sections/{sid}/events",
            json={
                "id": str(uuid.uuid4()),
                "status": status,
                "happened_at": when,
                "entered_at": when,
            },
            headers=admin,
        )
        assert r.status_code == 201, r.text

    event(ids["A"], "sown", "2026-11-05T06:00:00Z")
    event(ids["A"], "growing", "2026-12-01T06:00:00Z")
    event(ids["B"], "sown", "2026-11-10T06:00:00Z")

    # 5. copy the plan for next season
    copy = str(uuid.uuid4())
    body = {
        "id": copy,
        "agricultural_year": "2027-28",
        "season_type": "rabi",
        "name": "Rabi 2027-28",
        "start_date": "2027-11-01",
    }
    assert client.post(f"/api/plans/{plan}/copy", json=body, headers=admin).status_code == 201
    copied = client.get(f"/api/plans/{copy}", headers=admin).json()["sections"]
    assert len(copied) == 3
    assert all(s["current_status"] is None for s in copied)
    old = client.get(f"/api/plans/{plan}", headers=admin).json()["sections"]
    assert {s["name"]: s["current_status"] and s["current_status"]["status"] for s in old} == {
        "A": "growing",
        "B": "sown",
        "C": None,
    }

    # 6. locate points
    def locate(x, y, at):
        lon, lat = site.lonlat(x, y)
        r = client.get("/api/locate", params={"lat": lat, "lon": lon, "at": at}, headers=admin)
        assert r.status_code == 200, r.text
        return r.json()

    r = locate(50, 50, "2026-12-15T06:00:00Z")
    assert [(s["plan_id"], s["section_id"]) for s in r["sections"]] == [(plan, ids["A"])]
    r = locate(99.9, 50, "2026-12-15T06:00:00Z")  # in the 0.2 m overlap: both
    assert {s["section_id"] for s in r["sections"]} == {ids["A"], ids["B"]}
    r = locate(150, top + 2, "2026-12-15T06:00:00Z")  # on the path
    assert r["in_farm"] is True and r["sections"] == []
    r = locate(250, 50, "2027-12-15T06:00:00Z")  # next season: the copy's C
    c_copy = str(uuid.uuid5(uuid.UUID(copy), ids["C"]))
    assert [(s["plan_id"], s["section_id"]) for s in r["sections"]] == [(copy, c_copy)]
