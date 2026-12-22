"""Store the second model's non-secret preferences."""

from alembic import op
import sqlalchemy as sa


revision = "0012_model_reviewers"
down_revision = "0011_source_discovery"


def upgrade():
    op.create_table(
        "model_reviewers",
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
    )


def downgrade():
    op.drop_table("model_reviewers")
