"""Initial revision for a clean sender database."""

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Initialize Alembic version tracking before domain tables are added."""


def downgrade() -> None:
    """Remove the baseline revision marker."""
