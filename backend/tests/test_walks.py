"""Task 2.3: finishing a boundary walk (spec boundary-walk, design D3)."""

import uuid

import pytest
from pyproj import Geod
from sqlalchemy import text

from farmtwin.services.walks import dejitter

from .planning_helpers import finish, new_site, rect, upload, walk_points

GEOD = Geod(ellps="WGS84")


@pytest.fixture
def phone(new_device):
    dev, token = new_device()
    return dev, {"Authorization": f"Bearer {token}"}


def pyproj_area(polygon_geojson) -> float:
    lons, lats = zip(*polygon_geojson["coordinates"][0], strict=True)
    area, _ = GEOD.polygon_area_perimeter(lons, lats)
    return abs(area)


def test_square_with_spikes_and_standing_still(client, phone, engine):
    _, h = phone
    site = new_site()
    w = uuid.uuid4()
    # Two spikes 30 m outward (flagged impossible_jump at the walk limit), and the
    # walker stands still at the start for 10 points (dropped by the de-jitter).
    pts = walk_points(site, rect(0, 0, 100, 100), w, spikes={50: (0, -30), 120: (30, 0)})
    still = walk_points(site, [(0.1, 0.1), (0.2, 0.1), (0.1, 0.2)], w, spacing_m=0.05)[:10]
    for i, p in enumerate(still):
        p["recorded_at"] = pts[0]["recorded_at"].replace("04:00:00", f"03:59:{30 + i:02d}")
    pts = still + pts
    upload(client, h, pts)

    r = finish(client, h, w, len(pts))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["walk_id"] == str(w)
    assert body["points"] == {"total": len(pts), "clean": len(pts) - 2, "flagged": 2}
    assert body["area"]["m2"] == pytest.approx(10_000, rel=0.05)
    assert set(body["area"]) >= {"m2", "hectares", "acres", "killa"}
    assert body["polygon"]["type"] == "Polygon"
    # independent ellipsoidal check of the returned polygon
    assert pyproj_area(body["polygon"]) == pytest.approx(body["area"]["m2"], abs=0.05)
    with engine.connect() as c:
        flagged = c.execute(
            text(
                "SELECT count(*) FROM gps_point p JOIN point_quality q ON q.point_id = p.id "
                "WHERE p.walk_id = :w AND 'impossible_jump' = ANY(q.flags)"
            ),
            {"w": w},
        ).scalar_one()
    assert flagged == 2


def test_finish_before_all_points_synced(client, phone):
    _, h = phone
    w = uuid.uuid4()
    pts = walk_points(new_site(), rect(0, 0, 60, 60), w)
    upload(client, h, pts[:60])
    r = finish(client, h, w, len(pts))
    assert r.status_code == 409
    assert r.json() | {"message": None} == {
        "error": "walk_incomplete",
        "message": None,
        "stored": 60,
        "expected": len(pts),
    }
    upload(client, h, pts[60:])
    assert finish(client, h, w, len(pts)).status_code == 200


def test_finish_retried_gives_same_result(client, phone, engine):
    _, h = phone
    w = uuid.uuid4()
    pts = walk_points(new_site(), rect(0, 0, 50, 50), w)
    upload(client, h, pts)
    first = finish(client, h, w, len(pts))
    again = finish(client, h, w, len(pts))
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json()
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM walk WHERE id = :w"), {"w": w}).scalar() == 1


def test_too_few_clean_points(client, phone):
    _, h = phone
    w = uuid.uuid4()
    pts = walk_points(new_site(), [(0, 0), (50, 0), (25, 40)], w, spacing_m=1000)
    assert len(pts) == 3
    upload(client, h, pts)
    r = finish(client, h, w, 3)
    assert r.status_code == 422 and r.json()["error"] == "walk_too_small"


def test_tiny_area_rejected(client, phone):
    _, h = phone
    w = uuid.uuid4()
    pts = walk_points(new_site(), rect(0, 0, 2, 2), w, spacing_m=0.6)
    upload(client, h, pts)
    r = finish(client, h, w, len(pts))
    assert r.status_code == 422 and r.json()["error"] == "walk_too_small"


def test_figure_eight_rejected_with_location(client, phone, engine):
    _, h = phone
    site = new_site()
    w = uuid.uuid4()
    pts = walk_points(site, [(0, 0), (100, 100), (100, 0), (0, 100)], w)
    upload(client, h, pts)
    r = finish(client, h, w, len(pts))
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["error"] == "walk_self_intersecting"
    lon, lat = site.lonlat(50, 50)
    _, _, off = GEOD.inv(lon, lat, body["location"]["lon"], body["location"]["lat"])
    assert off < 5
    with engine.connect() as c:
        kept = c.execute(text("SELECT count(*) FROM gps_point WHERE walk_id = :w"), {"w": w})
        assert kept.scalar_one() == len(pts)
        assert c.execute(text("SELECT count(*) FROM walk WHERE id = :w"), {"w": w}).scalar() == 0


def test_more_points_than_claimed(client, phone):
    _, h = phone
    w = uuid.uuid4()
    pts = walk_points(new_site(), rect(0, 0, 50, 50), w)
    upload(client, h, pts)
    r = finish(client, h, w, len(pts) - 1)
    assert r.status_code == 409 and r.json()["error"] == "walk_count_mismatch"


def test_only_this_devices_points_count(client, phone, new_device):
    _, h = phone
    _, other = new_device()
    w = uuid.uuid4()
    pts = walk_points(new_site(), rect(0, 0, 50, 50), w)
    upload(client, h, pts)
    r = finish(client, {"Authorization": f"Bearer {other}"}, w, len(pts))
    assert r.status_code == 409 and r.json()["stored"] == 0


def test_admin_token_refused(client, admin_headers):
    r = finish(client, admin_headers, uuid.uuid4(), 10)
    assert r.status_code == 401


def test_dejitter():
    pts = [(76.0, 30.0), (76.000001, 30.0), (76.0001, 30.0), (76.0001, 30.0001), (76.0, 30.000001)]
    # 1e-6 deg of longitude is ~0.1 m: dropped; the last is 0.1 m from the first: dropped
    assert dejitter(pts) == [(76.0, 30.0), (76.0001, 30.0), (76.0001, 30.0001)]
