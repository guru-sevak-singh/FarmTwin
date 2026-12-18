"""Task 7.1: which section(s) a point was in (spec point-location, D11, D12)."""

import uuid

import pytest

from .planning_helpers import farm_with_boundary, new_plan, new_site, rect, walk_finished


@pytest.fixture
def farm(client, admin_headers, engine, new_device):
    dev, token = new_device()
    site = new_site()
    farm_with_boundary(client, admin_headers, engine, dev.id, site, rect(0, 0, 300, 300))
    h = admin_headers

    def section(plan, ring, crop="wheat"):
        w = walk_finished(engine, dev.id, site, ring)
        body = {
            "id": str(uuid.uuid4()),
            "name": crop,
            "crop": crop,
            "purpose": "cash_crop",
            "walk_id": str(w),
        }
        r = client.post(f"/api/plans/{plan}/sections", json=body, headers=h)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def locate(x, y, at):
        lon, lat = site.lonlat(x, y)
        r = client.get("/api/locate", params={"lat": lat, "lon": lon, "at": at}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    return {"section": section, "locate": locate, "token": token, "site": site}


def pairs(result):
    return {(s["plan_id"], s["section_id"]) for s in result["sections"]}


def test_late_night_point_in_india(client, admin_headers, farm):
    plan = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    a = farm["section"](plan, rect(0, 0, 100, 100))
    # 19:00 UTC on 31 Oct is 00:30 on 1 Nov in India: the plan is active
    assert pairs(farm["locate"](50, 50, "2026-10-31T19:00:00Z")) == {(plan, a)}
    # 18:00 UTC is 23:30 on 31 Oct in India: not yet
    assert pairs(farm["locate"](50, 50, "2026-10-31T18:00:00Z")) == set()


def test_two_overlapping_plans(client, admin_headers, farm):
    p = new_plan(client, admin_headers, start_date="2026-11-01", end_date="2027-03-31")["id"]
    q = new_plan(client, admin_headers, start_date="2026-12-01")["id"]
    a = farm["section"](p, rect(0, 0, 100, 100))
    c = farm["section"](q, rect(0, 0, 50, 300))
    assert pairs(farm["locate"](25, 25, "2026-12-15T06:00:00Z")) == {(p, a), (q, c)}
    # the end date is inclusive in the farm's time zone, then P stops
    assert pairs(farm["locate"](25, 25, "2027-03-31T18:00:00Z")) == {(p, a), (q, c)}
    assert pairs(farm["locate"](25, 25, "2027-03-31T18:30:00Z")) == {(q, c)}


def test_outside_every_section(client, admin_headers, farm):
    plan = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    farm["section"](plan, rect(0, 0, 100, 100))
    farm["section"](plan, rect(104, 0, 200, 100))  # a 4 m path between them
    r = farm["locate"](102, 50, "2026-12-01T06:00:00Z")
    assert r["in_farm"] is True and r["sections"] == []
    r = farm["locate"](500, 50, "2026-12-01T06:00:00Z")
    assert r["in_farm"] is False


def test_point_on_a_shared_edge(client, admin_headers, farm):
    plan = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    a = farm["section"](plan, rect(0, 0, 100, 100))
    b = farm["section"](plan, rect(100, 0, 200, 100))
    assert pairs(farm["locate"](100, 37.5, "2026-12-01T06:00:00Z")) == {(plan, a), (plan, b)}
    assert pairs(farm["locate"](100, 0, "2026-12-01T06:00:00Z")) == {(plan, a), (plan, b)}


def test_point_in_overlap_within_tolerance(client, admin_headers, farm):
    plan = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    a = farm["section"](plan, rect(0, 0, 100, 100))
    b = farm["section"](plan, rect(99.7, 0, 200, 100))
    assert pairs(farm["locate"](99.85, 50, "2026-12-01T06:00:00Z")) == {(plan, a), (plan, b)}


def test_drafts_archived_and_removed_ignored(client, admin_headers, farm):
    draft = new_plan(client, admin_headers)["id"]
    farm["section"](draft, rect(0, 0, 100, 100))
    archived = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    farm["section"](archived, rect(0, 0, 100, 100))
    client.patch(f"/api/plans/{archived}", json={"archived": True}, headers=admin_headers)
    live = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    gone = farm["section"](live, rect(0, 0, 100, 100))
    client.post(f"/api/sections/{gone}/remove", headers=admin_headers)
    r = farm["locate"](50, 50, "2026-12-01T06:00:00Z")
    assert r["in_farm"] is True and r["sections"] == []


def test_locate_by_point_id(client, admin_headers, farm):
    plan = new_plan(client, admin_headers, start_date="2026-11-01")["id"]
    a = farm["section"](plan, rect(0, 0, 100, 100), crop="mustard")
    lon, lat = farm["site"].lonlat(40, 60)
    pid = str(uuid.uuid4())
    point = {
        "id": pid,
        "recorded_at": "2026-12-01T11:00:00+05:30",
        "lat": lat,
        "lon": lon,
        "accuracy_m": 3.0,
    }
    r = client.post(
        "/api/device/points",
        json={"points": [point]},
        headers={"Authorization": f"Bearer {farm['token']}"},
    )
    assert r.json()["accepted"] == [pid]
    r = client.get("/api/locate", params={"point_id": pid}, headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["point"] == {"id": pid, "lat": lat, "lon": lon, "at": "2026-12-01T05:30:00Z"}
    assert body["sections"] == [
        {
            "plan_id": plan,
            "plan_name": "Rabi wheat",
            "section_id": a,
            "section_name": "mustard",
            "crop": "mustard",
            "purpose": "cash_crop",
        }
    ]


def test_unknown_point(client, admin_headers):
    r = client.get("/api/locate", params={"point_id": str(uuid.uuid4())}, headers=admin_headers)
    assert r.status_code == 404 and r.json()["error"] == "point_not_found"


def test_bad_queries(client, admin_headers):
    r = client.get("/api/locate", params={"lat": 30.7}, headers=admin_headers)
    assert r.status_code == 422 and r.json()["error"] == "invalid_query"
    r = client.get(
        "/api/locate",
        params={"lat": 30.7, "lon": 76.7, "at": "2026-12-01T06:00"},
        headers=admin_headers,
    )
    assert r.status_code == 422 and r.json()["error"] == "time_without_timezone"


def test_device_token_refused(client, farm):
    r = client.get(
        "/api/locate",
        params={"point_id": str(uuid.uuid4())},
        headers={"Authorization": f"Bearer {farm['token']}"},
    )
    assert r.status_code == 401
