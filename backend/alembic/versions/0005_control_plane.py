"""Add scoped credentials, sessions, object access and consent events."""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "credentials",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("principal", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.CheckConstraint("role IN ('admin', 'subject', 'partner', 'scanner')"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("digest"),
        sa.UniqueConstraint("organization_id", "role", "principal"),
    )
    op.create_table(
        "login_sessions",
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("credential_id", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["credential_id"],
            ["credentials.id"],
        ),
        sa.PrimaryKeyConstraint("digest"),
    )
    op.create_table(
        "partner_access",
        sa.Column("partner_id", sa.String(), nullable=False),
        sa.Column("subject_ref", sa.String(), nullable=False),
        sa.Column("service_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["partner_id"],
            ["partners.id"],
        ),
        sa.ForeignKeyConstraint(
            ["service_id"],
            ["api_services.id"],
        ),
        sa.ForeignKeyConstraint(
            ["subject_ref"],
            ["subjects.ref"],
        ),
        sa.PrimaryKeyConstraint("partner_id", "subject_ref", "service_id"),
    )
    op.create_table(
        "consent_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("grant_id", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("action IN ('grant', 'revoke')"),
        sa.ForeignKeyConstraint(
            ["grant_id"],
            ["consent_grants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("grant_id", "action"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("consent_events")
    op.drop_table("partner_access")
    op.drop_table("login_sessions")
    op.drop_table("credentials")
