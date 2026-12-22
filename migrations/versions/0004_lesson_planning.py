"""Add versioned lesson plans linked to local evidence."""

import sqlalchemy as sa
from alembic import op


revision = "0004_lesson_planning"
down_revision = "0003_teaching_evidence"


def upgrade():
    op.create_table(
        "lesson_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("template_key", sa.String(50), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("account_id", "template_key", name="uq_plan_template"),
    )
    op.create_table(
        "lesson_plan_versions",
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("lesson_plans.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("saved_at", sa.String(40), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("lesson_plan_versions")
    op.drop_table("lesson_plans")
