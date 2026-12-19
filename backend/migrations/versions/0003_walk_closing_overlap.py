"""Walk closing overlap: what was trimmed where the walk closed (boundary-walk-closing-overlap).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable, no default: no existing walk row is rewritten, and old walks read null
    # (nothing was trimmed from them).
    op.execute("ALTER TABLE walk ADD COLUMN closing_overlap jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE walk DROP COLUMN closing_overlap")
