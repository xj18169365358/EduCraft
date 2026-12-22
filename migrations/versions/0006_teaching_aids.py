"""Save private teaching aids and their authored versions."""

from alembic import op
import sqlalchemy as sa


revision = "0006_teaching_aids"
down_revision = "0005_source_monitoring"


def upgrade():
    op.create_table(
        "teaching_aids",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
    )
    op.create_index("ix_teaching_aids_account_id", "teaching_aids", ["account_id"])
    op.create_table(
        "teaching_aid_versions",
        sa.Column("aid_id", sa.String(32), sa.ForeignKey("teaching_aids.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("saved_at", sa.String(40), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("teaching_aid_versions")
    op.drop_table("teaching_aids")
