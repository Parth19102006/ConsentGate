"""Add heuristic classification and sanitized evidence to scanner findings."""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("findings", sa.Column("classification", sa.String()))
    op.add_column("findings", sa.Column("confidence_band", sa.String()))
    op.add_column("findings", sa.Column("evidence", sa.JSON()))


def downgrade() -> None:
    for column in ("evidence", "confidence_band", "classification"):
        op.drop_column("findings", column)
