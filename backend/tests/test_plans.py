"""Tasks 4.2 and 4.3: season plans and copying (spec season-planning)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from .planning_helpers import farm_with_boundary, new_plan, new_site, rect, walk_finished


@pytest.fixture
def farm(client, admin_headers, engine, new_device):
    dev, _ = new_device()
    site = new_site()
    boundary = farm_with_boundary(client, admin_headers, engine, dev.id, site, rect(0, 0, 300, 300))
    return {"device_id": dev.id, "site": site, "boundary": boundary}


# --- 4.2 create, list, read, patch, archive -----------------------------------------


def test_new_rabi_plan(client, admin_headers, farm):
    plan = new_plan(client, admin_headers)
    assert plan["agricultural_year"] == "2026-27" and plan["season_type"] == "rabi"
    assert plan["start_date"] is None and plan["end_date"] is None
    assert plan["farm_boundary_id"] == farm["boundary"]["id"]
    assert plan["farm_boundary_version"] == farm["boundary"]["version"]
    full = client.get(f"/api/plans/{plan['id']}", headers=admin_headers).json()
    assert full["sections"] == []
    assert full["farm_area"]["m2"] == pytest.approx(90_000, rel=1e-3)


def test_create_is_idempotent(client, admin_headers, farm):
    plan = new_plan(client, admin_headers)
    body = {k: plan[k] for k in ("id", "agricultural_year", "season_type", "name")}
    r = client.post("/api/plans", json=body, headers=admin_headers)
    assert r.status_code == 200 and r.json() == plan
    r = client.post("/api/plans", json=body | {"name": "Other"}, headers=admin_headers)
    assert r.status_code == 409 and r.json()["error"] == "id_conflict"


@pytest.mark.parametrize(
    ("over", "error"),
    [
        ({"agricultural_year": "2026-28"}, "invalid_agricultural_year"),
        ({"agricultural_year": "2026/27"}, "invalid_agricultural_year"),
        ({"season_type": "monsoon"}, "invalid_season_type"),
        ({"name": "  "}, "invalid_name"),
        ({"start_date": "2026-11-10", "end_date": "2026-11-01"}, "invalid_dates"),
    ],
)
def test_invalid_plan(client, admin_headers, farm, over, error):
    body = {"id": str(uuid.uuid4()), "agricultural_year": "2026-27", "season_type": "rabi",
            "name": "p"} | over  # fmt: skip
    r = client.post("/api/plans", json=body, headers=admin_headers)
    assert r.status_code == 422 and r.json()["error"] == error


def test_century_year(client, admin_headers, farm):
    assert new_plan(client, admin_headers, agricultural_year="2099-00")["agricultural_year"]


def test_device_token_cannot_write_plans(client, farm, new_device):
    _, token = new_device()
    body = {"id": str(uuid.uuid4()), "agricultural_year": "2026-27", "season_type": "rabi",
            "name": "p"}  # fmt: skip
    r = client.post("/api/plans", json=body, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_overlapping_plans_allowed(client, admin_headers, farm):
    a = new_plan(client, admin_headers, season_type="kharif", start_date="2026-06-01",
                 end_date="2026-10-31")  # fmt: skip
    b = new_plan(client, admin_headers, season_type="kharif", start_date="2026-07-01",
                 end_date="2026-11-30")  # fmt: skip
    assert a["id"] != b["id"]


def test_list_filter_order_and_archive(client, admin_headers, farm):
    year = f"{2100 + uuid.uuid4().int % 800}"
    year = f"{year}-{(int(year) + 1) % 100:02d}"
    p1 = new_plan(client, admin_headers, agricultural_year=year, name="first")
    p2 = new_plan(client, admin_headers, agricultural_year=year, name="second")

    def listed(**params):
        r = client.get("/api/plans", params={"agricultural_year": year} | params,
                       headers=admin_headers)  # fmt: skip
        return [p["id"] for p in r.json()["plans"]]

    assert listed() == [p2["id"], p1["id"]]  # newest first
    r = client.patch(f"/api/plans/{p1['id']}", json={"archived": True}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["archived"] is True
    assert listed() == [p2["id"]]
    assert listed(include_archived="true") == [p2["id"], p1["id"]]
    r = client.get(f"/api/plans/{p1['id']}", headers=admin_headers)
    assert r.status_code == 200 and r.json()["archived"] is True


def test_patch_dates_and_fields(client, admin_headers, farm):
    plan = new_plan(client, admin_headers, start_date="2026-11-01")
    url = f"/api/plans/{plan['id']}"
    r = client.patch(url, json={"end_date": "2027-04-15", "name": "Rabi 26"}, headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["end_date"] == "2027-04-15" and r.json()["name"] == "Rabi 26"
    again = client.patch(url, json={"end_date": "2027-04-15", "name": "Rabi 26"},
                         headers=admin_headers)  # fmt: skip
    assert again.json() == r.json()
    r = client.patch(url, json={"start_date": None}, headers=admin_headers)
    assert r.json()["start_date"] is None  # back to a draft
    r = client.patch(url, json={"end_date": "2026-01-01", "start_date": "2026-02-01"},
                     headers=admin_headers)  # fmt: skip
    assert r.status_code == 422 and r.json()["error"] == "invalid_dates"
    r = client.patch(url, json={"agricultural_year": "2027-29"}, headers=admin_headers)
    assert r.status_code == 422
    r = client.patch(url, json={"farm_boundary_id": str(uuid.uuid4())}, headers=admin_headers)
    assert r.status_code == 422 and r.json()["error"] == "invalid_field"


def test_unknown_plan(client, admin_headers):
    r = client.get(f"/api/plans/{uuid.uuid4()}", headers=admin_headers)
    assert r.status_code == 404 and r.json()["error"] == "plan_not_found"


# --- 4.3 copying --------------------------------------------------------------------


def insert_section(engine, plan_id, walk_id, crop, purpose, events=(), removed=False):
    """A section straight in the database, so copy tests don't depend on group 5."""
    sid, bid = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO section (id, plan_id, name, crop, purpose, current_boundary_id, "
                "removed_at) VALUES (:id, :p, :n, :c, :pu, :b, "
                "CASE WHEN :rm THEN now() END)"
            ),
            {
                "id": sid,
                "p": plan_id,
                "n": f"sec {crop}",
                "c": crop,
                "pu": purpose,
                "b": bid,
                "rm": removed,
            },  # fmt: skip
        )
        conn.execute(
            text(
                "INSERT INTO section_boundary (id, section_id, walk_id, geog, area_m2) "
                "SELECT :id, :s, id, polygon, area_m2 FROM walk WHERE id = :w"
            ),
            {"id": bid, "s": sid, "w": walk_id},
        )
        for i, status in enumerate(events):
            t = datetime(2025, 11, 1 + i, tzinfo=UTC)
            conn.execute(
                text(
                    "INSERT INTO section_status_event (id, section_id, kind, status, "
                    "happened_at, entered_at) VALUES (:id, :s, 'status', :st, :t, :t)"
                ),
                {"id": uuid.uuid4(), "s": sid, "st": status, "t": t},
            )
    return sid


def snapshot(engine, plan_id):
    """Every stored byte of a plan, its sections, boundaries and events, as text."""
    with engine.connect() as conn:
        return [
            conn.execute(text(sql), {"p": plan_id}).scalars().all()
            for sql in (
                "SELECT p::text FROM season_plan p WHERE id = :p",
                "SELECT s::text FROM section s WHERE plan_id = :p ORDER BY id",
                "SELECT b::text FROM section_boundary b JOIN section s ON s.id = b.section_id "
                "WHERE s.plan_id = :p ORDER BY b.id",
                "SELECT e::text FROM section_status_event e JOIN section s ON s.id = e.section_id "
                "WHERE s.plan_id = :p ORDER BY e.id",
            )
        ]


def test_copy_last_season(client, admin_headers, engine, farm):
    src = new_plan(client, admin_headers, agricultural_year="2025-26", name="Rabi 2025-26")
    site, dev = farm["site"], farm["device_id"]
    crops = [("wheat", "cash_crop"), ("berseem", "animal_fodder"), ("mustard", "cash_crop"),
             ("vegetables", "household_vegetables")]  # fmt: skip
    for i, (crop, purpose) in enumerate(crops):
        w = walk_finished(engine, dev, site, rect(i * 70, 0, i * 70 + 60, 100))
        insert_section(engine, src["id"], w, crop, purpose, events=["sown", "growing"])
    w = walk_finished(engine, dev, site, rect(0, 200, 50, 250))
    insert_section(engine, src["id"], w, "old", "other", removed=True)
    before = snapshot(engine, src["id"])

    new_id = str(uuid.uuid4())
    body = {"id": new_id, "agricultural_year": "2026-27", "season_type": "rabi",
            "name": "Rabi 2026-27"}  # fmt: skip
    r = client.post(f"/api/plans/{src['id']}/copy", json=body, headers=admin_headers)
    assert r.status_code == 201, r.text
    assert r.json()["source_plan_id"] == src["id"]
    assert r.json()["farm_boundary_id"] == src["farm_boundary_id"]

    old = client.get(f"/api/plans/{src['id']}", headers=admin_headers).json()["sections"]
    new = client.get(f"/api/plans/{new_id}", headers=admin_headers).json()["sections"]
    active_old = [s for s in old if s["removed_at"] is None]
    assert len(new) == 4
    by_id = {n["id"]: n for n in new}
    for o in active_old:
        n = by_id[str(uuid.uuid5(uuid.UUID(new_id), o["id"]))]
        assert (n["name"], n["crop"], n["purpose"]) == (o["name"], o["crop"], o["purpose"])
        assert n["boundary"]["polygon"] == o["boundary"]["polygon"]
        assert n["area"] == o["area"]
        assert n["current_status"] is None
        assert o["current_status"]["status"] == "growing"
    with engine.connect() as conn:
        n_events = conn.execute(
            text(
                "SELECT count(*) FROM section_status_event e JOIN section s ON s.id = e.section_id "
                "WHERE s.plan_id = :p"
            ),
            {"p": new_id},
        ).scalar_one()
        geog = text(
            "SELECT ST_AsBinary(b.geog) FROM section s "
            "JOIN section_boundary b ON b.id = s.current_boundary_id WHERE s.id = :s"
        )
        for o in active_old:
            nid = uuid.uuid5(uuid.UUID(new_id), o["id"])
            old_wkb = conn.execute(geog, {"s": uuid.UUID(o["id"])}).scalar_one()
            assert conn.execute(geog, {"s": nid}).scalar_one() == old_wkb
    assert n_events == 0
    assert snapshot(engine, src["id"]) == before  # source unchanged, byte for byte

    # retried copy: same plan and section ids, nothing new
    r = client.post(f"/api/plans/{src['id']}/copy", json=body, headers=admin_headers)
    assert r.status_code == 200
    again = client.get(f"/api/plans/{new_id}", headers=admin_headers).json()["sections"]
    assert sorted(s["id"] for s in again) == sorted(by_id)

    # same id for a different copy: conflict
    other = body | {"name": "Something else"}
    r = client.post(f"/api/plans/{src['id']}/copy", json=other, headers=admin_headers)
    assert r.status_code == 409 and r.json()["error"] == "id_conflict"


def test_copy_unknown_source(client, admin_headers, farm):
    body = {"id": str(uuid.uuid4()), "agricultural_year": "2026-27", "season_type": "rabi",
            "name": "x"}  # fmt: skip
    r = client.post(f"/api/plans/{uuid.uuid4()}/copy", json=body, headers=admin_headers)
    assert r.status_code == 404 and r.json()["error"] == "plan_not_found"
