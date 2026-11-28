"""Persist versioned compatibility assessments."""

import sqlalchemy as sa
from alembic import op

revision = "0005_assessments"
down_revision = "0004_discovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "match_assessments",
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), primary_key=True),
        sa.Column("job_version", sa.Integer, primary_key=True),
        sa.Column("profile_revision", sa.Integer, primary_key=True),
        sa.Column("config_key", sa.String(64), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("match_assessments")
