"""Task 6.1: the section status log (spec section-status), and the plan overview."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from .planning_helpers import farm_with_boundary, new_plan, new_site, rect, walk_finished


@pytest.fixture
def ctx(client, admin_headers, engine, new_device):
    dev, _ = new_device()
    site = new_site()
    farm_with_boundary(client, admin_headers, engine, dev.id, site, rect(0, 0, 300, 300))
    plan = new_plan(client, admin_headers)["id"]

    def section(ring=None, **over):
        w = walk_finished(engine, dev.id, site, ring or rect(0, 0, 50, 50))
        body = {
            "id": str(uuid.uuid4()),
            "crop": "wheat",
            "purpose": "cash_crop",
            "walk_id": str(w),
        } | over
        r = client.post(f"/api/plans/{plan}/sections", json=body, headers=admin_headers)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return client, admin_headers, plan, section


def iso(d: datetime) -> str:
    return d.isoformat()


def ev(client, h, sid, **body):
    body = {"id": str(uuid.uuid4())} | body
    return client.post(f"/api/sections/{sid}/events", json=body, headers=h)


def current(client, h, sid):
    return client.get(f"/api/sections/{sid}", headers=h).json()["current_status"]


NOV3 = datetime(2026, 11, 3, 6, 0, tzinfo=UTC)
NOV10 = datetime(2026, 11, 10, 6, 0, tzinfo=UTC)
DEC1 = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
DEC5 = datetime(2026, 12, 5, 6, 0, tzinfo=UTC)


def test_backdated_sowing(ctx):
    client, h, _, section = ctx
    sid = section()
    r = ev(
        client,
        h,
        sid,
        status="sown",
        happened_at=iso(NOV3),
        entered_at="2026-11-10T11:30:00+05:30",
        note="by hand",
    )
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["happened_at"] == "2026-11-03T06:00:00Z" and e["entered_at"] == "2026-11-10T06:00:00Z"
    assert e["received_at"].endswith("Z") and e["note"] == "by hand"
    assert current(client, h, sid)["status"] == "sown"

    again = client.post(
        f"/api/sections/{sid}/events",
        json={
            "id": e["id"],
            "status": "sown",
            "happened_at": iso(NOV3),
            "entered_at": iso(NOV10),
            "note": "by hand",
        },
        headers=h,
    )
    assert again.status_code == 200 and again.json() == e
    other = client.post(
        f"/api/sections/{sid}/events",
        json={
            "id": e["id"],
            "status": "growing",
            "happened_at": iso(NOV3),
            "entered_at": iso(NOV10),
        },
        headers=h,
    )
    assert other.status_code == 409 and other.json()["error"] == "id_conflict"


def test_event_in_the_future(ctx):
    client, h, _, section = ctx
    sid = section()
    now = datetime.now(UTC)
    r = ev(
        client,
        h,
        sid,
        status="sown",
        happened_at=iso(now + timedelta(hours=2)),
        entered_at=iso(now),
    )
    assert r.status_code == 422 and r.json()["error"] == "happened_at_in_future"
    r = ev(
        client,
        h,
        sid,
        status="sown",
        happened_at=iso(now + timedelta(minutes=30)),
        entered_at=iso(now),
    )
    assert r.status_code == 201


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"status": "ripe", "happened_at": "2026-11-03T00:00:00Z"}, "invalid_status"),
        ({"status": "sown", "happened_at": "2026-11-03T00:00:00"}, "time_without_timezone"),
        ({"status": "sown"}, "invalid_time"),
    ],
)
def test_invalid_events(ctx, body, error):
    client, h, _, section = ctx
    r = ev(client, h, section(), entered_at=iso(NOV10), **body)
    assert r.status_code == 422 and r.json()["error"] == error


def test_resowing_after_harvest(ctx):
    client, h, _, section = ctx
    sid = section()
    ev(client, h, sid, status="harvested", happened_at=iso(NOV3), entered_at=iso(NOV3))
    r = ev(client, h, sid, status="sown", happened_at=iso(NOV10), entered_at=iso(NOV10))
    assert r.status_code == 201
    assert current(client, h, sid)["status"] == "sown"


def test_wrong_status_corrected_by_retraction(ctx):
    client, h, _, section = ctx
    sid = section()
    ev(client, h, sid, status="growing", happened_at=iso(NOV10), entered_at=iso(NOV10))
    wrong = ev(
        client, h, sid, status="harvested", happened_at=iso(DEC1), entered_at=iso(DEC1)
    ).json()
    assert current(client, h, sid)["status"] == "harvested"

    r = ev(client, h, sid, retracts=wrong["id"], entered_at=iso(DEC5), note="mistake")
    assert r.status_code == 201, r.text
    retract = r.json()
    assert retract["kind"] == "retract" and retract["retracts"] == wrong["id"]
    assert current(client, h, sid)["status"] == "growing"

    hist = client.get(f"/api/sections/{sid}/events", headers=h).json()["events"]
    marked = next(e for e in hist if e["id"] == wrong["id"])
    assert marked["retracted"] is True and marked["retracted_by"] == retract["id"]
    assert retract["id"] in {e["id"] for e in hist}

    r = ev(client, h, sid, retracts=wrong["id"], entered_at=iso(DEC5))
    assert r.status_code == 409 and r.json()["error"] == "already_retracted"
    # the retraction itself, retried, is not "retracting twice"
    again = client.post(
        f"/api/sections/{sid}/events",
        json={
            "id": retract["id"],
            "retracts": wrong["id"],
            "entered_at": iso(DEC5),
            "note": "mistake",
        },
        headers=h,
    )
    assert again.status_code == 200
    r = ev(client, h, sid, retracts=retract["id"], entered_at=iso(DEC5))
    assert r.status_code == 422 and r.json()["error"] == "cannot_retract_retract"
    r = ev(client, h, sid, retracts=str(uuid.uuid4()), entered_at=iso(DEC5))
    assert r.status_code == 404 and r.json()["error"] == "event_not_found"


def test_late_entry_of_earlier_event(ctx):
    client, h, _, section = ctx
    sid = section()
    ev(client, h, sid, status="growing", happened_at=iso(DEC1), entered_at=iso(DEC1))
    ev(client, h, sid, status="sown", happened_at=iso(NOV3), entered_at=iso(DEC5))
    assert current(client, h, sid)["status"] == "growing"


def test_ties_broken_by_entered_at_then_id(ctx):
    client, h, _, section = ctx
    sid = section()
    ev(client, h, sid, status="sown", happened_at=iso(NOV3), entered_at=iso(NOV10))
    ev(client, h, sid, status="growing", happened_at=iso(NOV3), entered_at=iso(NOV3))
    assert current(client, h, sid)["status"] == "sown"  # same happened_at, later entry
    ids = sorted([uuid.uuid4(), uuid.uuid4()])
    sid2 = section(rect(100, 100, 150, 150))
    ev(
        client,
        h,
        sid2,
        id=str(ids[1]),
        status="fallow",
        happened_at=iso(NOV3),
        entered_at=iso(NOV3),
    )
    ev(
        client,
        h,
        sid2,
        id=str(ids[0]),
        status="planned",
        happened_at=iso(NOV3),
        entered_at=iso(NOV3),
    )
    assert current(client, h, sid2)["status"] == "fallow"  # all equal: larger id wins


def test_full_history(ctx):
    client, h, _, section = ctx
    sid = section()
    statuses = ["planned", "land_preparation", "sown", "growing", "harvesting"]
    created = [
        ev(
            client,
            h,
            sid,
            status=s,
            happened_at=iso(NOV3 + timedelta(days=i)),
            entered_at=iso(NOV3 + timedelta(days=i)),
        ).json()
        for i, s in enumerate(statuses)
    ]
    ev(client, h, sid, retracts=created[4]["id"], entered_at=iso(DEC1))
    hist = client.get(f"/api/sections/{sid}/events", headers=h).json()["events"]
    assert len(hist) == 6
    assert [e["status"] for e in hist[:5]] == statuses
    assert [e["retracted"] for e in hist] == [False] * 4 + [True, False]
    assert all(e["happened_at"].endswith("Z") for e in hist)
    assert current(client, h, sid)["status"] == "growing"


def test_unknown_section(ctx):
    client, h, _, _ = ctx
    r = ev(client, h, str(uuid.uuid4()), status="sown", happened_at=iso(NOV3), entered_at=iso(NOV3))
    assert r.status_code == 404 and r.json()["error"] == "section_not_found"


def test_plan_overview(ctx):
    client, h, plan, section = ctx
    a = section(rect(0, 0, 150, 300))  # half the farm
    b = section(rect(150, 0, 300, 150))  # a quarter
    section(rect(150, 150, 300, 300), crop="berseem", purpose="animal_fodder")
    ev(client, h, a, status="sown", happened_at=iso(NOV3), entered_at=iso(NOV3))
    ev(client, h, b, status="land_preparation", happened_at=iso(NOV3), entered_at=iso(NOV3))
    view = client.get(f"/api/plans/{plan}", headers=h).json()
    secs = view["sections"]
    assert len(secs) == 3
    assert [s["share_of_farm_pct"] for s in secs] == pytest.approx([50, 25, 25], abs=0.01)
    assert all(set(s["area"]) >= {"m2", "hectares", "acres", "killa"} for s in secs)
    assert [s["current_status"] and s["current_status"]["status"] for s in secs] == [
        "sown",
        "land_preparation",
        None,
    ]
