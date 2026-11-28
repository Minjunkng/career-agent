"""Private, revisioned career records for the local owner."""

import sqlalchemy as sa
from alembic import op

revision = "0003_career_bank"
down_revision = "0002_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profiles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.execute(sa.text("INSERT INTO profiles (id, revision, data) VALUES (1, 0, '{}')"))
    op.create_table(
        "career_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("profile_id", sa.Integer, sa.ForeignKey("profiles.id"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=True, unique=True),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_table(
        "career_record_versions",
        sa.Column("record_id", sa.String(36), sa.ForeignKey("career_records.id"), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("data", sa.JSON, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("career_record_versions")
    op.drop_table("career_records")
    op.drop_table("profiles")
