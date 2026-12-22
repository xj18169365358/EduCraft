"""Add provenance and bibliographic attributes to structured sources."""

from alembic import op
import sqlalchemy as sa


revision = "0007_knowledge_profiles"
down_revision = "0006_teaching_aids"


def upgrade():
    op.add_column("knowledge_documents", sa.Column("source_profile", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("knowledge_documents", "source_profile")
