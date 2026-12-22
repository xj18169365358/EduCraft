"""Retain human trust notices separately from passage and policy reviews."""

from alembic import op
import sqlalchemy as sa


revision = "0013_source_trust"
down_revision = "0012_model_reviewers"


def upgrade():
    op.create_table(
        "knowledge_trust_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.String(70), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("note", sa.String(400), nullable=False),
        sa.Column("basis_url", sa.String(2083), nullable=False),
        sa.Column("reviewer", sa.String(60), nullable=False),
        sa.Column("reviewed_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_knowledge_trust_reviews_document_id", "knowledge_trust_reviews", ["document_id"])


def downgrade():
    op.drop_table("knowledge_trust_reviews")
