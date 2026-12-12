"""Tracking core schema: devices, machines, assignments, GPS points, quality, settings.

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Extensions are database-wide and installed into public (shared by test schemas).
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public")
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public")

    op.execute("""
        CREATE TABLE device (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name          text NOT NULL UNIQUE,
            token_sha256  text NOT NULL UNIQUE,
            status        text NOT NULL DEFAULT 'active'
                          CONSTRAINT device_status_check CHECK (status IN ('active', 'revoked')),
            created_at    timestamptz NOT NULL DEFAULT now(),
            revoked_at    timestamptz
        )
    """)

    op.execute("""
        CREATE TABLE machine (
            id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name           text NOT NULL UNIQUE,
            type           text NOT NULL,
            max_speed_kmh  double precision
                           CONSTRAINT machine_speed_check
                           CHECK (max_speed_kmh IS NULL OR max_speed_kmh > 0),
            created_at     timestamptz NOT NULL DEFAULT now()
        )
    """)

    # [start, end): a device is on at most one machine at a time and vice versa.
    op.execute("""
        CREATE TABLE assignment (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            device_id   uuid NOT NULL REFERENCES device(id),
            machine_id  uuid NOT NULL REFERENCES machine(id),
            valid       tstzrange NOT NULL
                        CONSTRAINT assignment_valid_check
                        CHECK (NOT isempty(valid) AND lower(valid) IS NOT NULL
                               AND lower_inc(valid) AND NOT upper_inc(valid)),
            created_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT assignment_device_no_overlap
                EXCLUDE USING gist (device_id WITH =, valid WITH &&),
            CONSTRAINT assignment_machine_no_overlap
                EXCLUDE USING gist (machine_id WITH =, valid WITH &&)
        )
    """)

    # Raw points: exact values plus the original JSON; geog is generated from lon/lat.
    op.execute("""
        CREATE TABLE gps_point (
            id                   uuid PRIMARY KEY,
            device_id            uuid NOT NULL REFERENCES device(id),
            recorded_at          timestamptz NOT NULL,
            received_at          timestamptz NOT NULL DEFAULT now(),
            lat                  double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
            lon                  double precision NOT NULL CHECK (lon BETWEEN -180 AND 180),
            altitude_m           double precision,
            accuracy_m           double precision,
            vertical_accuracy_m  double precision,
            speed_mps            double precision,
            bearing_deg          double precision,
            battery_pct          double precision,
            provider             text,
            raw                  jsonb NOT NULL,
            geog                 geography(Point, 4326) NOT NULL GENERATED ALWAYS AS
                                 (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED
        )
    """)
    op.execute("CREATE INDEX gps_point_device_time ON gps_point (device_id, recorded_at, id)")
    op.execute("CREATE INDEX gps_point_device_received ON gps_point (device_id, received_at)")
    op.execute("CREATE INDEX gps_point_geog ON gps_point USING gist (geog)")

    # Design D4: raw points can never be changed or removed, by anyone.
    op.execute("""
        CREATE FUNCTION gps_point_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'gps_point rows are immutable: % is not allowed', TG_OP
                USING HINT = 'Raw GPS data is never modified or deleted (FarmTwin design D4).';
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER gps_point_no_update_delete
        BEFORE UPDATE OR DELETE ON gps_point
        FOR EACH ROW EXECUTE FUNCTION gps_point_immutable()
    """)
    op.execute("""
        CREATE TRIGGER gps_point_no_truncate
        BEFORE TRUNCATE ON gps_point
        FOR EACH STATEMENT EXECUTE FUNCTION gps_point_immutable()
    """)

    op.execute("""
        CREATE TABLE point_quality (
            point_id     uuid PRIMARY KEY REFERENCES gps_point(id),
            flags        text[] NOT NULL DEFAULT '{}',
            computed_at  timestamptz NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE TABLE upload_conflict (
            id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            point_id     uuid NOT NULL,
            device_id    uuid NOT NULL REFERENCES device(id),
            payload      jsonb NOT NULL,
            received_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX upload_conflict_point ON upload_conflict (point_id)")

    op.execute("""
        CREATE TABLE settings (
            id                       smallint PRIMARY KEY DEFAULT 1
                                     CONSTRAINT settings_single_row CHECK (id = 1),
            accuracy_threshold_m     double precision NOT NULL DEFAULT 20
                                     CHECK (accuracy_threshold_m >= 0),
            default_speed_limit_kmh  double precision NOT NULL DEFAULT 40
                                     CHECK (default_speed_limit_kmh > 0),
            max_spike_run            integer NOT NULL DEFAULT 5 CHECK (max_spike_run >= 1),
            future_tolerance_s       double precision NOT NULL DEFAULT 300
                                     CHECK (future_tolerance_s >= 0),
            segment_gap_s            double precision NOT NULL DEFAULT 120
                                     CHECK (segment_gap_s > 0),
            backfill_threshold_s     double precision NOT NULL DEFAULT 120
                                     CHECK (backfill_threshold_s >= 0),
            updated_at               timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("INSERT INTO settings (id) VALUES (1)")


def downgrade() -> None:
    # Dropping the table is the only way to remove points; the triggers go with it.
    for table in (
        "settings",
        "upload_conflict",
        "point_quality",
        "gps_point",
        "assignment",
        "machine",
        "device",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    op.execute("DROP FUNCTION IF EXISTS gps_point_immutable()")
    # Extensions are left in place: they are database-wide and may be shared.
