"""Private résumé import batches and immutable source segments."""

import sqlalchemy as sa
from alembic import op

revision = "0008_import_provenance"
down_revision = "0007_application_attempts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "career_import_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("profile_id", sa.Integer, sa.ForeignKey("profiles.id"), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("format", sa.String(12), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("profile_id", "format", "source_hash"),
    )
    op.create_table(
        "career_import_segments",
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("career_import_batches.id"),
                  primary_key=True),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("record_id", sa.String(36), sa.ForeignKey("career_records.id"), nullable=False,
                  unique=True),
        sa.Column("source", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("career_import_segments")
    op.drop_table("career_import_batches")
