"""Store discovery schedules and source health."""

import sqlalchemy as sa
from alembic import op

revision = "0004_discovery"
down_revision = "0003_career_bank"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_sources",
        sa.Column("id", sa.String(120), primary_key=True),
        sa.Column("next_poll", sa.String(40), nullable=False),
        sa.Column("lease", sa.String(36), nullable=True),
        sa.Column("lease_until", sa.String(40), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
    )
    op.create_index("ix_job_sources_due", "job_sources", ["enabled", "next_poll"])


def downgrade() -> None:
    op.drop_table("job_sources")
