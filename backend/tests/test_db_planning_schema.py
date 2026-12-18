"""Task 1.1: migration 0002 and the append-only protection of planning tables (D7)."""

import uuid
from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from farmtwin.db.engine import make_engine

from .conftest import BACKEND_DIR
from .planning_helpers import insert_walk, new_site, rect


@pytest.fixture
def planning_rows(engine, new_device):
    """One row in every planning table; returns their ids."""
    dev, _ = new_device()
    site = new_site()
    ids = {k: uuid.uuid4() for k in ("farm", "fb", "plan", "section", "sb", "event")}
    with engine.begin() as conn:
        ids["walk"] = insert_walk(conn, dev.id, site, rect(0, 0, 100, 100))
        conn.execute(
            text("INSERT INTO farm (id, name) VALUES (:id, 'schema test')"), {"id": ids["farm"]}
        )
        conn.execute(
            text(
                "INSERT INTO farm_boundary (id, farm_id, version, walk_id, geog, area_m2) "
                "SELECT :id, :f, 1, w.id, w.polygon, w.area_m2 FROM walk w WHERE w.id = :w"
            ),
            {"id": ids["fb"], "f": ids["farm"], "w": ids["walk"]},
        )
        conn.execute(
            text(
                "INSERT INTO season_plan (id, farm_id, farm_boundary_id, agricultural_year, "
                "season_type, name) VALUES (:id, :f, :fb, '2026-27', 'rabi', 'p')"
            ),
            {"id": ids["plan"], "f": ids["farm"], "fb": ids["fb"]},
        )
        conn.execute(
            text(
                "INSERT INTO section (id, plan_id, crop, purpose, current_boundary_id) "
                "VALUES (:id, :p, 'wheat', 'cash_crop', :sb)"
            ),
            {"id": ids["section"], "p": ids["plan"], "sb": ids["sb"]},
        )
        conn.execute(
            text(
                "INSERT INTO section_boundary (id, section_id, walk_id, geog, area_m2) "
                "SELECT :id, :s, w.id, w.polygon, w.area_m2 FROM walk w WHERE w.id = :w"
            ),
            {"id": ids["sb"], "s": ids["section"], "w": ids["walk"]},
        )
        conn.execute(
            text(
                "INSERT INTO section_status_event (id, section_id, kind, status, happened_at, "
                "entered_at) VALUES (:id, :s, 'status', 'sown', :t, :t)"
            ),
            {"id": ids["event"], "s": ids["section"], "t": datetime(2026, 11, 3, tzinfo=UTC)},
        )
    return ids


@pytest.mark.parametrize(
    ("table", "key", "update"),
    [
        ("farm_boundary", "fb", "version = 99"),
        ("section_boundary", "sb", "area_m2 = 1"),
        ("section_status_event", "event", "status = 'harvested'"),
        ("walk", "walk", "area_m2 = 1"),
    ],
)
def test_append_only_tables_reject_update_and_delete(engine, planning_rows, table, key, update):
    rid = planning_rows[key]
    for statement in (
        f"UPDATE {table} SET {update} WHERE id = :id",
        f"DELETE FROM {table} WHERE id = :id",
        f"TRUNCATE {table} CASCADE",
    ):
        with pytest.raises(DBAPIError, match="immutable"), engine.begin() as conn:
            conn.execute(text(statement), {"id": rid})
    with engine.connect() as conn:
        assert (
            conn.execute(
                text(f"SELECT count(*) FROM {table} WHERE id = :id"), {"id": rid}
            ).scalar_one()
            == 1
        )


def test_walk_may_go_from_unfinished_to_finished_once(engine, new_device):
    dev, _ = new_device()
    wid = uuid.uuid4()
    finish = (
        "UPDATE walk SET polygon = ST_GeogFromText('POLYGON((76 30, 76.001 30, 76.001 30.001, "
        "76 30))'), area_m2 = 5000, clean_point_count = 4, finished_at = now() WHERE id = :id"
    )
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO walk (id, device_id, point_count) VALUES (:id, :d, 4)"),
            {"id": wid, "d": dev.id},
        )
        conn.execute(text(finish), {"id": wid})
    with pytest.raises(DBAPIError, match="immutable"), engine.begin() as conn:
        conn.execute(text(finish), {"id": wid})


def test_event_can_be_retracted_only_once(engine, planning_rows):
    t = datetime(2026, 11, 4, tzinfo=UTC)
    insert = text(
        "INSERT INTO section_status_event (id, section_id, kind, retracts, happened_at, "
        "entered_at) VALUES (:id, :s, 'retract', :r, :t, :t)"
    )
    args = {"s": planning_rows["section"], "r": planning_rows["event"], "t": t}
    with engine.begin() as conn:
        conn.execute(insert, args | {"id": uuid.uuid4()})
    with pytest.raises(IntegrityError, match="retract_once"), engine.begin() as conn:
        conn.execute(insert, args | {"id": uuid.uuid4()})


def test_new_settings_defaults(engine):
    with engine.connect() as conn:
        row = conn.execute(text("SELECT * FROM settings")).mappings().one()
    assert row["walk_speed_limit_kmh"] == 15
    assert row["bigha_m2"] is None
    # section_tolerance_m may have been changed by a test that restores it afterwards
    assert row["section_tolerance_m"] >= 0


def test_upgrade_downgrade_upgrade(db_url):
    """0002 can be rolled back to 0001 (dropping only its own objects) and re-applied."""
    schema = "test_mig_" + uuid.uuid4().hex[:10]
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["url"] = db_url
    cfg.attributes["schema"] = schema
    eng = make_engine(db_url, schema=schema)

    def tables():
        with eng.connect() as conn:
            return set(
                conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = :s"), {"s": schema}
                ).scalars()
            )

    def columns(table):
        with eng.connect() as conn:
            return set(
                conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = :s AND table_name = :t"
                    ),
                    {"s": schema, "t": table},
                ).scalars()
            )

    try:
        command.upgrade(cfg, "head")
        assert {"farm", "walk", "section", "section_status_event"} <= tables()
        assert "walk_id" in columns("gps_point")
        command.downgrade(cfg, "0001")
        assert not {"farm", "walk", "farm_boundary", "season_plan", "section"} & tables()
        assert {"gps_point", "settings", "device"} <= tables()
        assert "walk_id" not in columns("gps_point")
        assert "bigha_m2" not in columns("settings")
        command.upgrade(cfg, "head")
        assert "season_plan" in tables()
    finally:
        eng.dispose()
        cleanup = make_engine(db_url)
        with cleanup.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        cleanup.dispose()
