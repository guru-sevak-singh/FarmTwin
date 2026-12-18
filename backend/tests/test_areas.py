"""Task 3.1: geodesic areas and display units (spec area-units)."""

import pytest
from pyproj import Geod
from sqlalchemy import text

from farmtwin.services import areas

GEOD = Geod(ellps="WGS84")


def geodesic_square(lon: float, lat: float, side_m: float = 100.0):
    """Corners of a polygon with geodesic sides of `side_m` and right angles: east,
    north, west from the start (the fourth side closes back to the start)."""
    pts = [(lon, lat)]
    for azimuth in (90.0, 0.0, 270.0):
        lon, lat, _ = GEOD.fwd(lon, lat, azimuth, side_m)
        pts.append((lon, lat))
    return pts


@pytest.fixture
def bigha(engine):
    """Set the bigha size for one test and put the old value back."""
    with engine.connect() as conn:
        before = conn.execute(text("SELECT bigha_m2 FROM settings")).scalar_one()

    def set_(value):
        with engine.begin() as conn:
            conn.execute(text("UPDATE settings SET bigha_m2 = :v"), {"v": value})

    yield set_
    set_(before)


def test_known_square_postgis_matches_pyproj(engine):
    pts = geodesic_square(76.7794, 30.7333)
    wkt = "POLYGON((" + ", ".join(f"{x!r} {y!r}" for x, y in [*pts, pts[0]]) + "))"
    with engine.connect() as conn:
        postgis = conn.execute(text("SELECT ST_Area(ST_GeogFromText(:w))"), {"w": wkt}).scalar_one()
    lons, lats = zip(*pts, strict=True)
    ref = abs(GEOD.polygon_area_perimeter(lons, lats)[0])
    assert postgis == pytest.approx(10_000, abs=1)
    assert ref == pytest.approx(10_000, abs=1)
    # a spherical fallback would be ~0.3 % (30 m2) off; the ellipsoid agrees to cm2
    assert postgis == pytest.approx(ref, abs=0.05)


def test_area_object_units():
    a = areas.area(4 * areas.M2_PER_ACRE, None)
    assert a == {"m2": 16187.43, "hectares": 1.618743, "acres": 4.0, "killa": 4.0}


def test_bigha_shown_when_configured():
    assert areas.area(10_117.16, 2_529.29)["bigha"] == 4.0
    assert "bigha" not in areas.area(10_117.16, None)


def test_share_of_farm():
    assert areas.share_pct(areas.M2_PER_ACRE, 4 * areas.M2_PER_ACRE) == 25.0


def test_units_endpoint_without_bigha(client, admin_headers, bigha):
    bigha(None)
    r = client.get("/api/units", headers=admin_headers)
    assert r.status_code == 200
    names = [u["name"] for u in r.json()["units"]]
    assert names == ["m2", "hectares", "acres", "killa"]
    assert r.json()["units"][2]["m2"] == 4046.8564224


def test_units_endpoint_with_bigha(client, admin_headers, bigha):
    bigha(2529.29)
    units = client.get("/api/units", headers=admin_headers).json()["units"]
    assert units[-1] == {"name": "bigha", "m2": 2529.29}


def test_units_needs_admin_token(client, new_device):
    _, token = new_device()
    assert client.get("/api/units", headers={"Authorization": f"Bearer {token}"}).status_code == 401
