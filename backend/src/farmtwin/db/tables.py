"""Table definitions (SQLAlchemy Core). The schema itself is created by Alembic
migrations in `backend/migrations`; these definitions must stay in step with them."""

from geoalchemy2 import Geography
from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    Column,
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
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("id = 1", name="settings_single_row"),
)
