"""Helpers for farm-planning tests: shapes drawn in metres in UTM zone 43N (Punjab),
converted exactly to WGS84 longitude/latitude, and walks stored straight in the
database (the walk-finish path itself is tested in test_walks.py).

Shapes are in UTM grid metres. Here (76.8 E, about 180 km from the zone's central
meridian) a grid metre is about 1.00004 true metres, so areas on the ellipsoid are
about 0.008% larger than grid areas: compare areas with a relative tolerance.

Every test draws on its own `Site`, kilometres away from any other test's, because
the farm is a single row shared by the whole test session.
"""

import itertools
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pyproj import Transformer
from sqlalchemy import Connection, text

UTM_EPSG = 32643
_TO_LONLAT = Transformer.from_crs(UTM_EPSG, 4326, always_xy=True)
_TO_UTM = Transformer.from_crs(4326, UTM_EPSG, always_xy=True)

# Near Chandigarh; sites are laid out in a grid 5 km apart from here.
_BASE_E, _BASE_N = _TO_UTM.transform(76.7794, 30.7333)
_sites = itertools.count()

Ring = list[tuple[float, float]]


@dataclass(frozen=True)
class Site:
    e0: float
    n0: float

    def lonlat(self, x: float, y: float) -> tuple[float, float]:
        return _TO_LONLAT.transform(self.e0 + x, self.n0 + y)

    def wkt(self, ring: Ring) -> str:
        pts = [self.lonlat(x, y) for x, y in ring]
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        return "POLYGON((" + ", ".join(f"{lon!r} {lat!r}" for lon, lat in pts) + "))"


def new_site() -> Site:
    i = next(_sites)
    return Site(_BASE_E + (i % 20) * 5000.0, _BASE_N + (i // 20) * 5000.0)


def rect(x0: float, y0: float, x1: float, y1: float) -> Ring:
    """Counter-clockwise rectangle."""
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def insert_walk(conn: Connection, device_id: uuid.UUID, site: Site, ring: Ring) -> uuid.UUID:
    """A finished walk whose polygon is `ring`, without uploading points."""
    wid = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO walk (id, device_id, point_count, clean_point_count, polygon, area_m2, "
            "finished_at) SELECT :id, :d, :n, :n, g, ST_Area(g), now() "
            "FROM (SELECT ST_GeogFromText(:wkt) AS g) s"
        ),
        {"id": wid, "d": device_id, "n": len(ring), "wkt": site.wkt(ring)},
    )
    return wid


# --- walks as uploaded GPS points --------------------------------------------------

WALK_T0 = datetime(2026, 12, 5, 4, 0, tzinfo=UTC)


def walk_points(
    site: Site,
    ring: Ring,
    walk_id: uuid.UUID | str,
    *,
    spacing_m: float = 2.5,
    dt_s: float = 2.0,
    t0: datetime = WALK_T0,
    spikes: dict[int, tuple[float, float]] | None = None,
) -> list[dict]:
    """Point payloads walking around `ring` (closed back to its start) every
    `spacing_m` metres, `dt_s` seconds apart, accuracy 3 m. `spikes` moves point i by
    (dx, dy) metres."""
    xy: list[tuple[float, float]] = []
    closed = [*ring, ring[0]]
    for (x0, y0), (x1, y1) in itertools.pairwise(closed):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / spacing_m))
        xy.extend((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n))
    for i, (dx, dy) in (spikes or {}).items():
        xy[i] = (xy[i][0] + dx, xy[i][1] + dy)
    out = []
    for i, (x, y) in enumerate(xy):
        lon, lat = site.lonlat(x, y)
        out.append(
            {
                "id": str(uuid.uuid4()),
                "recorded_at": (t0 + timedelta(seconds=i * dt_s)).isoformat(),
                "lat": lat,
                "lon": lon,
                "accuracy_m": 3.0,
                "walk_id": str(walk_id),
            }
        )
    return out


def upload(client, headers: dict, points: list[dict]) -> None:
    for i in range(0, len(points), 500):
        r = client.post("/api/device/points", json={"points": points[i : i + 500]}, headers=headers)
        assert r.status_code == 200 and not r.json()["rejected"], r.text


def finish(client, headers: dict, walk_id, point_count: int):
    return client.post(
        f"/api/device/walks/{walk_id}/finish", json={"point_count": point_count}, headers=headers
    )


# --- farm and plans through the API ------------------------------------------------


def walk_finished(engine, device_id, site: Site, ring: Ring) -> uuid.UUID:
    with engine.begin() as conn:
        return insert_walk(conn, device_id, site, ring)


def farm_with_boundary(client, admin_headers, engine, device_id, site: Site, ring: Ring) -> dict:
    """Make sure the farm exists and give it a new boundary version drawn on `site`."""
    r = client.put("/api/farm", json={"name": "Test farm"}, headers=admin_headers)
    assert r.status_code == 200, r.text
    w = walk_finished(engine, device_id, site, ring)
    r = client.post(
        "/api/farm/boundaries",
        json={"id": str(uuid.uuid4()), "walk_id": str(w)},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def new_plan(client, admin_headers, **over) -> dict:
    body = {
        "id": str(uuid.uuid4()),
        "agricultural_year": "2026-27",
        "season_type": "rabi",
        "name": "Rabi wheat",
    } | over
    r = client.post("/api/plans", json=body, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()
