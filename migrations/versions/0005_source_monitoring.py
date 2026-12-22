"""Keep source fingerprints, scheduled checks and human policy reviews."""

import sqlalchemy as sa
from alembic import op


revision = "0005_source_monitoring"
down_revision = "0004_lesson_planning"


def upgrade():
    op.add_column("knowledge_checks", sa.Column("observed_sha256", sa.String(64), nullable=True))
    op.create_table(
        "knowledge_monitors",
        sa.Column("document_id", sa.String(70), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("interval_hours", sa.Integer(), nullable=False),
        sa.Column("next_check", sa.String(40), nullable=False),
        sa.CheckConstraint("interval_hours IN (24, 168, 336)", name="monitor_interval_hours"),
    )
    op.create_index("ix_knowledge_monitors_next_check", "knowledge_monitors", ["next_check"])
    op.create_table(
        "knowledge_policy_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.String(70), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("classification", sa.String(20), nullable=False),
        sa.Column("basis", sa.String(400), nullable=False),
        sa.Column("basis_url", sa.String(2083), nullable=False),
        sa.Column("reviewer", sa.String(60), nullable=False),
        sa.Column("reviewed_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_knowledge_policy_reviews_document_id", "knowledge_policy_reviews", ["document_id"])


def downgrade():
    op.drop_table("knowledge_policy_reviews")
    op.drop_table("knowledge_monitors")
    op.drop_column("knowledge_checks", "observed_sha256")
