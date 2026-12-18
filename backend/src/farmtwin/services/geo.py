"""Small geometry helpers shared by the planning services (design D1)."""

import json
from typing import Any

from sqlalchemy import Connection, text


def utm_srid(lon: float, lat: float) -> int:
    """EPSG code of the WGS84 UTM zone containing (lon, lat), e.g. 32643 for most
    of Punjab. Used only for transformed working copies; nothing is stored in UTM."""
    zone = min(int((lon + 180.0) // 6.0) + 1, 60)
    return (32600 if lat >= 0 else 32700) + zone


def utm_srid_of(conn: Connection, geog_sql: str, params: dict[str, Any]) -> int:
    """UTM zone of the centroid of a geography given as an SQL expression."""
    lon, lat = conn.execute(
        text(f"SELECT ST_X(c), ST_Y(c) FROM (SELECT ST_Centroid(({geog_sql})::geometry) c) s"),
        params,
    ).one()
    return utm_srid(lon, lat)


def geojson(value: str) -> dict[str, Any]:
    """Parse ST_AsGeoJSON output (longitude/latitude, WGS84)."""
    return json.loads(value)


# Full double precision: GeoJSON coordinates must not round the stored vertices.
GEOJSON_DIGITS = 15
