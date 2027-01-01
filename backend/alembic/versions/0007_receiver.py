"""Receiver manifest revisions and bounded replay claims."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "receiver_manifests",
        sa.Column("organization_id", sa.String(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("schema_body", sa.String(), nullable=False),
        sa.Column("published", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "receiver_replays",
        sa.Column("organization_id", sa.String(), primary_key=True),
        sa.Column("transfer_id", sa.String(), primary_key=True),
        sa.Column("expires_at", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("receiver_replays")
    op.drop_table("receiver_manifests")
