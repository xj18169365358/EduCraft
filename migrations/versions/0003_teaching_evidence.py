"""Persist teaching cases and immutable versions of their evidence chains."""

import sqlalchemy as sa
from alembic import op


revision = "0003_teaching_evidence"
down_revision = "0002_knowledge_library"


def upgrade():
    op.create_table(
        "teaching_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("template_key", sa.String(60), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("account_id", "template_key", name="uq_teaching_case_template"),
    )
    op.create_table(
        "teaching_chain_versions",
        sa.Column("case_id", sa.Integer(), sa.ForeignKey("teaching_cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("saved_at", sa.String(40), nullable=False),
        sa.Column("chain", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("teaching_chain_versions")
    op.drop_table("teaching_cases")
