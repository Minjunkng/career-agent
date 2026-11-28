"""Durable, unique application submission intents."""

import sqlalchemy as sa
from alembic import op

revision = "0007_application_attempts"
down_revision = "0006_resume_artifacts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "submission_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "application_id", sa.String(36), sa.ForeignKey("applications.id"), nullable=False,
        ),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("snapshots.id"), nullable=False),
        sa.Column("state", sa.String(25), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("application_id"),
        sa.UniqueConstraint("snapshot_id"),
    )


def downgrade():
    op.drop_table("submission_attempts")
