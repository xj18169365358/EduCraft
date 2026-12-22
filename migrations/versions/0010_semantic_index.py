"""Keep optional local embedding preferences and rebuildable vectors."""

from alembic import op
import sqlalchemy as sa


revision = "0010_semantic_index"
down_revision = "0009_workspace_sharing"


def upgrade():
    op.create_table(
        "embedding_settings",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("model", sa.String(120), nullable=False),
    )
    op.create_table(
        "knowledge_vectors",
        sa.Column("model_digest", sa.String(64), primary_key=True),
        sa.Column("passage_id", sa.Integer(), sa.ForeignKey("knowledge_passages.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("unit_vector", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("knowledge_vectors")
    op.drop_table("embedding_settings")
