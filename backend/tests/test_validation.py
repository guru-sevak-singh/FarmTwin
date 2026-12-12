import uuid
from datetime import UTC, datetime

import pytest

from farmtwin.ingest.validation import Rejected, ValidPoint, validate_batch, validate_point


def pt(**over):
    base = {
        "id": str(uuid.uuid4()),
        "recorded_at": "2026-12-01T10:00:00.123Z",
        "lat": 30.7333148,
        "lon": 76.7794179,
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not ...}


def reason(item):
    r = validate_point(item)
    assert isinstance(r, Rejected), r
    return r.reason


def test_minimal_point_valid_and_optionals_none():
    r = validate_point(pt())
    assert isinstance(r, ValidPoint)
    assert r.recorded_at == datetime(2026, 12, 1, 10, 0, 0, 123000, tzinfo=UTC)
    assert r.altitude_m is None and r.accuracy_m is None and r.provider is None
    assert r.lat == 30.7333148  # exact, no rounding


def test_offset_converted_to_utc():
    r = validate_point(pt(recorded_at="2026-12-01T15:30:00+05:30"))
    assert r.recorded_at == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def test_unknown_fields_ignored_but_kept_raw():
    item = pt(foo="bar")
    r = validate_point(item)
    assert isinstance(r, ValidPoint) and r.raw["foo"] == "bar"


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({"id": ...}, "id_missing"),
        ({"id": "nope"}, "id_invalid"),
        ({"id": 5}, "id_invalid"),
        ({"recorded_at": ...}, "recorded_at_missing"),
        ({"recorded_at": "2026-12-01T10:00:00"}, "recorded_at_no_timezone"),
        ({"recorded_at": "yesterday"}, "recorded_at_invalid"),
        ({"recorded_at": 1733047200}, "recorded_at_invalid"),
        ({"lat": ...}, "lat_missing"),
        ({"lon": None}, "lon_missing"),
        ({"lat": 123.0}, "lat_out_of_range"),
        ({"lat": -90.0001}, "lat_out_of_range"),
        ({"lon": 180.5}, "lon_out_of_range"),
        ({"lat": "30.7"}, "lat_not_a_number"),
        ({"lat": True}, "lat_not_a_number"),
        ({"accuracy_m": -1}, "accuracy_m_out_of_range"),
        ({"speed_mps": -0.1}, "speed_mps_out_of_range"),
        ({"bearing_deg": 360}, "bearing_deg_out_of_range"),
        ({"battery_pct": 101}, "battery_pct_out_of_range"),
        ({"provider": 7}, "provider_invalid"),
    ],
)
def test_rejection_reasons(over, expected):
    assert reason(pt(**over)) == expected


def test_boundary_values_accepted():
    r = validate_point(pt(lat=90, lon=-180, bearing_deg=0, battery_pct=100, accuracy_m=0))
    assert isinstance(r, ValidPoint)


def test_non_object_rejected():
    assert validate_point([1, 2]) == Rejected(None, "not_an_object")


def test_rejected_echoes_id():
    item = pt(lat=999)
    assert validate_point(item).id == item["id"]


def test_mixed_batch():
    items = [pt() for _ in range(9)] + [pt(lat=123.0)]
    valid, rejected = validate_batch(items)
    assert len(valid) == 9
    assert [r.reason for r in rejected] == ["lat_out_of_range"]
