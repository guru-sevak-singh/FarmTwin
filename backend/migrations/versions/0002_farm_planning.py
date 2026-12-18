"""Farm planning: farm, boundary versions, walks, season plans, sections, status log.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Append-only tables (design D7): rows are never changed or removed.
_APPEND_ONLY = ("farm_boundary", "section_boundary", "section_status_event")


def upgrade() -> None:
    # --- tracking core additions (D8) ---------------------------------------------
    # Adding a nullable column rewrites nothing, so no gps_point row is touched.
    op.execute("ALTER TABLE gps_point ADD COLUMN walk_id uuid")
    op.execute(
        "CREATE INDEX gps_point_walk ON gps_point (walk_id, device_id) WHERE walk_id IS NOT NULL"
    )
    op.execute("""
        ALTER TABLE settings
            ADD COLUMN section_tolerance_m double precision NOT NULL DEFAULT 0.5
                CONSTRAINT settings_section_tolerance_check CHECK (section_tolerance_m >= 0),
            ADD COLUMN walk_speed_limit_kmh double precision NOT NULL DEFAULT 15
                CONSTRAINT settings_walk_speed_check CHECK (walk_speed_limit_kmh > 0),
            ADD COLUMN bigha_m2 double precision
                CONSTRAINT settings_bigha_check CHECK (bigha_m2 IS NULL OR bigha_m2 > 0)
    """)

    # --- farm --------------------------------------------------------------------
    op.execute("""
        CREATE TABLE farm (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name        text NOT NULL,
            timezone    text NOT NULL DEFAULT 'Asia/Kolkata',
            created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)

    # A walk row exists once a walk has been finished successfully (design D3).
    op.execute("""
        CREATE TABLE walk (
            id                 uuid PRIMARY KEY,
            device_id          uuid NOT NULL REFERENCES device(id),
            point_count        integer NOT NULL CHECK (point_count > 0),
            clean_point_count  integer CHECK (clean_point_count >= 0),
            polygon            geography(Polygon, 4326),
            area_m2            double precision CHECK (area_m2 > 0),
            finished_at        timestamptz,
            CONSTRAINT walk_finished_complete CHECK (
                (finished_at IS NULL) = (polygon IS NULL)
                AND (finished_at IS NULL) = (area_m2 IS NULL)
                AND (finished_at IS NULL) = (clean_point_count IS NULL)
            )
        )
    """)

    op.execute("""
        CREATE TABLE farm_boundary (
            id          uuid PRIMARY KEY,
            farm_id     uuid NOT NULL REFERENCES farm(id),
            version     integer NOT NULL CHECK (version >= 1),
            walk_id     uuid NOT NULL REFERENCES walk(id),
            geog        geography(Polygon, 4326) NOT NULL,
            area_m2     double precision NOT NULL CHECK (area_m2 > 0),
            created_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT farm_boundary_version_unique UNIQUE (farm_id, version)
        )
    """)

    op.execute("""
        CREATE TABLE season_plan (
            id                 uuid PRIMARY KEY,
            farm_id            uuid NOT NULL REFERENCES farm(id),
            farm_boundary_id   uuid NOT NULL REFERENCES farm_boundary(id),
            agricultural_year  text NOT NULL
                               CONSTRAINT season_plan_year_format
                               CHECK (agricultural_year ~ '^[0-9]{4}-[0-9]{2}$'),
            season_type        text NOT NULL
                               CONSTRAINT season_plan_season_check
                               CHECK (season_type IN ('rabi', 'kharif', 'zaid', 'other')),
            name               text NOT NULL,
            start_date         date,
            end_date           date,
            archived           boolean NOT NULL DEFAULT false,
            created_at         timestamptz NOT NULL DEFAULT now(),
            source_plan_id     uuid REFERENCES season_plan(id),
            CONSTRAINT season_plan_dates_check
                CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
        )
    """)
    op.execute("CREATE INDEX season_plan_year ON season_plan (agricultural_year)")

    # current_boundary_id points at section_boundary, which is created in the same
    # transaction as the section: the foreign key is checked at commit.
    op.execute("""
        CREATE TABLE section (
            id                   uuid PRIMARY KEY,
            plan_id              uuid NOT NULL REFERENCES season_plan(id),
            name                 text,
            crop                 text NOT NULL,
            purpose              text NOT NULL
                                 CONSTRAINT section_purpose_check
                                 CHECK (purpose IN ('cash_crop', 'animal_fodder',
                                                    'household_vegetables', 'other')),
            current_boundary_id  uuid NOT NULL,
            removed_at           timestamptz,
            created_at           timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX section_plan ON section (plan_id)")

    op.execute("""
        CREATE TABLE section_boundary (
            id          uuid PRIMARY KEY,
            section_id  uuid NOT NULL REFERENCES section(id),
            walk_id     uuid NOT NULL REFERENCES walk(id),
            geog        geography(Polygon, 4326) NOT NULL,
            area_m2     double precision NOT NULL CHECK (area_m2 > 0),
            created_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX section_boundary_section ON section_boundary (section_id)")
    op.execute("CREATE INDEX section_boundary_geog ON section_boundary USING gist (geog)")
    op.execute("""
        ALTER TABLE section ADD CONSTRAINT section_current_boundary_fk
            FOREIGN KEY (current_boundary_id) REFERENCES section_boundary(id)
            DEFERRABLE INITIALLY DEFERRED
    """)

    op.execute("""
        CREATE TABLE section_status_event (
            id           uuid PRIMARY KEY,
            section_id   uuid NOT NULL REFERENCES section(id),
            kind         text NOT NULL CHECK (kind IN ('status', 'retract')),
            status       text
                         CONSTRAINT section_status_event_status_check
                         CHECK (status IN ('planned', 'land_preparation', 'sown', 'growing',
                                           'harvesting', 'harvested', 'fallow')),
            retracts     uuid REFERENCES section_status_event(id),
            happened_at  timestamptz NOT NULL,
            entered_at   timestamptz NOT NULL,
            received_at  timestamptz NOT NULL DEFAULT now(),
            note         text,
            CONSTRAINT section_status_event_shape_check CHECK (
                (kind = 'status' AND status IS NOT NULL AND retracts IS NULL)
                OR (kind = 'retract' AND status IS NULL AND retracts IS NOT NULL)
            )
        )
    """)
    op.execute("CREATE INDEX section_status_event_section ON section_status_event (section_id)")
    # An event can be retracted only once (D7).
    op.execute("""
        CREATE UNIQUE INDEX section_status_event_retract_once
            ON section_status_event (retracts) WHERE retracts IS NOT NULL
    """)

    # --- append-only protection (D7) ---------------------------------------------
    op.execute("""
        CREATE FUNCTION farmtwin_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% rows are immutable: % is not allowed', TG_TABLE_NAME, TG_OP
                USING HINT = 'Planning history is append-only (FarmTwin design D7).';
        END
        $$
    """)
    for table in _APPEND_ONLY:
        op.execute(f"""
            CREATE TRIGGER {table}_no_update_delete
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION farmtwin_append_only()
        """)
        op.execute(f"""
            CREATE TRIGGER {table}_no_truncate
            BEFORE TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION farmtwin_append_only()
        """)

    # walk: exactly one update is allowed, from unfinished to finished, and it may
    # only fill in the result. After that the row is frozen.
    op.execute("""
        CREATE FUNCTION walk_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE'
               AND OLD.finished_at IS NULL AND NEW.finished_at IS NOT NULL
               AND NEW.id = OLD.id AND NEW.device_id = OLD.device_id
               AND NEW.point_count = OLD.point_count THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'walk rows are immutable: % is not allowed', TG_OP
                USING HINT = 'A walk can only go from unfinished to finished once (design D7).';
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER walk_no_update_delete
        BEFORE UPDATE OR DELETE ON walk
        FOR EACH ROW EXECUTE FUNCTION walk_guard()
    """)
    op.execute("""
        CREATE TRIGGER walk_no_truncate
        BEFORE TRUNCATE ON walk
        FOR EACH STATEMENT EXECUTE FUNCTION farmtwin_append_only()
    """)


def downgrade() -> None:
    # Drops only what 0002 created. Dropping a table removes its triggers.
    for table in (
        "section_status_event",
        "section_boundary",
        "section",
        "season_plan",
        "farm_boundary",
        "walk",
        "farm",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS walk_guard()")
    op.execute("DROP FUNCTION IF EXISTS farmtwin_append_only()")
    op.execute("DROP INDEX IF EXISTS gps_point_walk")
    op.execute("ALTER TABLE gps_point DROP COLUMN IF EXISTS walk_id")
    op.execute("""
        ALTER TABLE settings
            DROP COLUMN IF EXISTS section_tolerance_m,
            DROP COLUMN IF EXISTS walk_speed_limit_kmh,
            DROP COLUMN IF EXISTS bigha_m2
    """)
