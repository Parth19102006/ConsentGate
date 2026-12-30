"""Record redacted coverage and stable cross-run finding keys."""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scan_runs", sa.Column("spec_revision", sa.String()))
    op.add_column("scan_runs", sa.Column("fixture_revision", sa.String()))
    op.add_column("scan_runs", sa.Column("reason_code", sa.String()))
    op.add_column("scan_runs", sa.Column("coverage", sa.JSON()))
    with op.batch_alter_table("findings") as batch:
        batch.add_column(sa.Column("finding_key", sa.String()))
        batch.create_unique_constraint("uq_run_finding", ["run_id", "finding_key"])


def downgrade() -> None:
    with op.batch_alter_table("findings") as batch:
        batch.drop_constraint("uq_run_finding", type_="unique")
        batch.drop_column("finding_key")
    for column in ("coverage", "reason_code", "fixture_revision", "spec_revision"):
        op.drop_column("scan_runs", column)
