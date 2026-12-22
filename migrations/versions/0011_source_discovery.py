"""Track approved government source feeds and observed candidate documents."""

from alembic import op
import sqlalchemy as sa


revision = "0011_source_discovery"
down_revision = "0010_semantic_index"


def upgrade():
    op.create_table(
        "knowledge_feeds",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("url", sa.String(2083), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("keyword", sa.String(100), nullable=False),
        sa.Column("hours", sa.Integer(), nullable=False),
        sa.Column("next_check", sa.String(40), nullable=True),
        sa.Column("last_check", sa.String(40), nullable=True),
        sa.Column("last_success", sa.String(40), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("detail", sa.String(300), nullable=False),
        sa.UniqueConstraint("url", "method", "keyword", name="uq_knowledge_feed_scope"),
    )
    op.create_index("ix_knowledge_feeds_next_check", "knowledge_feeds", ["next_check"])
    op.create_table(
        "knowledge_feed_candidates",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("feed_id", sa.String(32), sa.ForeignKey("knowledge_feeds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("url", sa.String(2083), nullable=False),
        sa.Column("detected_at", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("downloaded_at", sa.String(40), nullable=True),
        sa.Column("digest", sa.String(64), nullable=True),
        sa.Column("file_format", sa.String(8), nullable=True),
        sa.Column("document_id", sa.String(70), sa.ForeignKey("knowledge_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.String(40), nullable=True),
        sa.Column("approved_by", sa.String(60), nullable=True),
        sa.Column("note", sa.String(300), nullable=False),
        sa.UniqueConstraint("feed_id", "url", name="uq_feed_candidate_url"),
    )
    op.create_index("ix_knowledge_feed_candidates_feed_id", "knowledge_feed_candidates", ["feed_id"])


def downgrade():
    op.drop_table("knowledge_feed_candidates")
    op.drop_table("knowledge_feeds")
