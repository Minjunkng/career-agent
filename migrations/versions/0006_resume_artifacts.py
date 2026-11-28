"""Store immutable résumé artifacts and their generation state."""

import sqlalchemy as sa
from alembic import op

revision = "0006_resume_artifacts"
down_revision = "0005_assessments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "resume_artifacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("job_version", sa.Integer, nullable=False),
        sa.Column("profile_revision", sa.Integer, nullable=False),
        sa.Column("config_key", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("job_id", "job_version", "profile_revision", "config_key"),
    )


def downgrade() -> None:
    op.drop_table("resume_artifacts")
