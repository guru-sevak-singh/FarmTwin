import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError


def _device_and_point(conn):
    dev = conn.execute(
        text("INSERT INTO device (name, token_sha256) VALUES (:n, :h) RETURNING id"),
        {"n": f"dev-{uuid.uuid4()}", "h": uuid.uuid4().hex * 2},
    ).scalar_one()
    pid = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO gps_point (id, device_id, recorded_at, lat, lon, raw) "
            "VALUES (:id, :d, :t, 30.7333148, 76.7794179, '{}')"
        ),
        {"id": pid, "d": dev, "t": datetime(2026, 12, 1, tzinfo=UTC)},
    )
    return dev, pid


def test_point_stored_with_generated_geography(engine):
    with engine.begin() as conn:
        _, pid = _device_and_point(conn)
        row = conn.execute(
            text(
                "SELECT lat, lon, ST_Y(geog::geometry), ST_X(geog::geometry), "
                "received_at FROM gps_point WHERE id = :id"
            ),
            {"id": pid},
        ).one()
    assert row[0] == 30.7333148 and row[1] == 76.7794179
    assert row[2] == pytest.approx(30.7333148, abs=1e-12)
    assert row[3] == pytest.approx(76.7794179, abs=1e-12)
    assert row[4].utcoffset().total_seconds() == 0  # session runs in UTC


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE gps_point SET lat = 0 WHERE id = :id",
        "DELETE FROM gps_point WHERE id = :id",
        "TRUNCATE gps_point CASCADE",
    ],
)
def test_raw_points_are_immutable(engine, statement):
    with engine.begin() as conn:
        _, pid = _device_and_point(conn)
    with pytest.raises(DBAPIError, match="immutable"), engine.begin() as conn:
        conn.execute(text(statement), {"id": pid})
    with engine.connect() as conn:
        assert (
            conn.execute(text("SELECT lat FROM gps_point WHERE id = :id"), {"id": pid}).scalar_one()
            == 30.7333148
        )


def test_assignment_overlap_rejected_by_database(engine):
    with engine.begin() as conn:
        dev, _ = _device_and_point(conn)
        m1, m2 = (
            conn.execute(
                text("INSERT INTO machine (name, type) VALUES (:n, 'tractor') RETURNING id"),
                {"n": f"m-{uuid.uuid4()}"},
            ).scalar_one()
            for _ in range(2)
        )
        conn.execute(
            text(
                "INSERT INTO assignment (device_id, machine_id, valid) "
                "VALUES (:d, :m, tstzrange('2026-11-01', NULL, '[)'))"
            ),
            {"d": dev, "m": m1},
        )
    with pytest.raises(IntegrityError, match="assignment_device_no_overlap"), engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO assignment (device_id, machine_id, valid) "
                "VALUES (:d, :m, tstzrange('2026-11-15', NULL, '[)'))"
            ),
            {"d": dev, "m": m2},
        )


def test_settings_has_defaults(engine):
    with engine.connect() as conn:
        row = conn.execute(text("SELECT * FROM settings")).mappings().one()
    assert row["accuracy_threshold_m"] == 20 and row["max_spike_run"] == 5
