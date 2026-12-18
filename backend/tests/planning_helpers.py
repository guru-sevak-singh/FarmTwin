"""Helpers for farm-planning tests: shapes drawn in metres in UTM zone 43N (Punjab),
converted exactly to WGS84 longitude/latitude, and walks stored straight in the
database (the walk-finish path itself is tested in test_walks.py).

Every test draws on its own `Site`, kilometres away from any other test's, because
the farm is a single row shared by the whole test session.
"""

import itertools
import uuid
from dataclasses import dataclass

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
