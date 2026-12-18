"""Table definitions (SQLAlchemy Core). The schema itself is created by Alembic
migrations in `backend/migrations`; these definitions must stay in step with them."""

from geoalchemy2 import Geography
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    MetaData,
    SmallInteger,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID

metadata = MetaData()

device = Table(
    "device",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("name", Text, nullable=False, unique=True),
    Column("token_sha256", Text, nullable=False, unique=True),
    Column("status", Text, nullable=False, server_default="active"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("revoked_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('active', 'revoked')", name="device_status_check"),
)

machine = Table(
    "machine",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("name", Text, nullable=False, unique=True),
    Column("type", Text, nullable=False),
    Column("max_speed_kmh", Float),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("max_speed_kmh IS NULL OR max_speed_kmh > 0", name="machine_speed_check"),
)

# `valid` is [start, end): start inclusive, end exclusive, open end = no upper bound.
# Overlaps per device and per machine are prevented by exclusion constraints.
assignment = Table(
    "assignment",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("device_id", UUID(as_uuid=True), ForeignKey("device.id"), nullable=False),
    Column("machine_id", UUID(as_uuid=True), ForeignKey("machine.id"), nullable=False),
    Column("valid", TSTZRANGE, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

gps_point = Table(
    "gps_point",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("device_id", UUID(as_uuid=True), ForeignKey("device.id"), nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("altitude_m", Float),
    Column("accuracy_m", Float),
    Column("vertical_accuracy_m", Float),
    Column("speed_mps", Float),
    Column("bearing_deg", Float),
    Column("battery_pct", Float),
    Column("provider", Text),
    Column("raw", JSONB, nullable=False),
    # The boundary walk the point was recorded during (spec gps-ingestion), if any.
    Column("walk_id", UUID(as_uuid=True)),
    # Generated in the database from lon/lat; never written by the app.
    Column("geog", Geography("POINT", srid=4326, spatial_index=False), nullable=False),
)

point_quality = Table(
    "point_quality",
    metadata,
    Column("point_id", UUID(as_uuid=True), ForeignKey("gps_point.id"), primary_key=True),
    Column("flags", ARRAY(Text), nullable=False, server_default="{}"),
    Column("computed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

upload_conflict = Table(
    "upload_conflict",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("point_id", UUID(as_uuid=True), nullable=False),
    Column("device_id", UUID(as_uuid=True), ForeignKey("device.id"), nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

settings = Table(
    "settings",
    metadata,
    Column("id", SmallInteger, primary_key=True, server_default="1"),
    Column("accuracy_threshold_m", Float, nullable=False, server_default="20"),
    Column("default_speed_limit_kmh", Float, nullable=False, server_default="40"),
    Column("max_spike_run", Integer, nullable=False, server_default="5"),
    Column("future_tolerance_s", Float, nullable=False, server_default="300"),
    Column("segment_gap_s", Float, nullable=False, server_default="120"),
    Column("backfill_threshold_s", Float, nullable=False, server_default="120"),
    Column("section_tolerance_m", Float, nullable=False, server_default="0.5"),
    Column("walk_speed_limit_kmh", Float, nullable=False, server_default="15"),
    Column("bigha_m2", Float),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("id = 1", name="settings_single_row"),
)


# --- farm planning (migration 0002) ------------------------------------------------
# Append-only tables are protected by triggers; see the migration.


def _polygon(name: str, nullable: bool = False) -> Column:
    return Column(name, Geography("POLYGON", srid=4326, spatial_index=False), nullable=nullable)


farm = Table(
    "farm",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
    Column("name", Text, nullable=False),
    Column("timezone", Text, nullable=False, server_default="Asia/Kolkata"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

walk = Table(
    "walk",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("device_id", UUID(as_uuid=True), ForeignKey("device.id"), nullable=False),
    Column("point_count", Integer, nullable=False),
    Column("clean_point_count", Integer),
    _polygon("polygon", nullable=True),
    Column("area_m2", Float),
    Column("finished_at", DateTime(timezone=True)),
)

farm_boundary = Table(
    "farm_boundary",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("farm_id", UUID(as_uuid=True), ForeignKey("farm.id"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("walk_id", UUID(as_uuid=True), ForeignKey("walk.id"), nullable=False),
    _polygon("geog"),
    Column("area_m2", Float, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

season_plan = Table(
    "season_plan",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("farm_id", UUID(as_uuid=True), ForeignKey("farm.id"), nullable=False),
    Column("farm_boundary_id", UUID(as_uuid=True), ForeignKey("farm_boundary.id"), nullable=False),
    Column("agricultural_year", Text, nullable=False),
    Column("season_type", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("archived", Boolean, nullable=False, server_default="false"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("source_plan_id", UUID(as_uuid=True), ForeignKey("season_plan.id")),
)

section = Table(
    "section",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("plan_id", UUID(as_uuid=True), ForeignKey("season_plan.id"), nullable=False),
    Column("name", Text),
    Column("crop", Text, nullable=False),
    Column("purpose", Text, nullable=False),
    Column("current_boundary_id", UUID(as_uuid=True), nullable=False),
    Column("removed_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

section_boundary = Table(
    "section_boundary",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("section_id", UUID(as_uuid=True), ForeignKey("section.id"), nullable=False),
    Column("walk_id", UUID(as_uuid=True), ForeignKey("walk.id"), nullable=False),
    _polygon("geog"),
    Column("area_m2", Float, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

section_status_event = Table(
    "section_status_event",
    metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("section_id", UUID(as_uuid=True), ForeignKey("section.id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("status", Text),
    Column("retracts", UUID(as_uuid=True), ForeignKey("section_status_event.id")),
    Column("happened_at", DateTime(timezone=True), nullable=False),
    Column("entered_at", DateTime(timezone=True), nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("note", Text),
)
