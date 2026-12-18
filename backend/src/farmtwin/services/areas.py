"""Display units for areas (spec area-units). Areas are always computed from
boundaries on the WGS84 ellipsoid and stored in m²; units are applied on output."""

from typing import Any

M2_PER_HECTARE = 10_000.0
M2_PER_ACRE = 4_046.8564224  # international acre
M2_PER_KILLA = M2_PER_ACRE  # 1 killa = 1 acre (Punjab)


def area(m2: float, bigha_m2: float | None) -> dict[str, float]:
    """An area in every unit; `bigha` only when a bigha size is configured."""
    out = {
        "m2": round(m2, 2),
        "hectares": round(m2 / M2_PER_HECTARE, 6),
        "acres": round(m2 / M2_PER_ACRE, 6),
        "killa": round(m2 / M2_PER_KILLA, 6),
    }
    if bigha_m2 is not None:
        out["bigha"] = round(m2 / bigha_m2, 6)
    return out


def units(bigha_m2: float | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [
        {"name": "m2", "m2": 1.0},
        {"name": "hectares", "m2": M2_PER_HECTARE},
        {"name": "acres", "m2": M2_PER_ACRE},
        {"name": "killa", "m2": M2_PER_KILLA},
    ]
    if bigha_m2 is not None:
        out.append({"name": "bigha", "m2": bigha_m2})
    return out


def share_pct(part_m2: float, whole_m2: float) -> float:
    """Percentage of `whole`, computed on request and never stored."""
    return round(part_m2 / whole_m2 * 100.0, 3)
