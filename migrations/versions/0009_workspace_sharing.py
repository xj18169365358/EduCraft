"""Store explicitly submitted teaching material snapshots and their review history."""

from alembic import op
import sqlalchemy as sa


revision = "0009_workspace_sharing"
down_revision = "0008_workspace_members"


def upgrade():
    op.create_table(
        "workspace_shares",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("aid_id", sa.String(32), sa.ForeignKey("teaching_aids.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aid_version", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(12), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("purpose", sa.String(500), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("permission", sa.String(300), nullable=False),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("aid_id", "aid_version", name="uq_aid_shared_version"),
    )
    op.create_index("ix_workspace_shares_status", "workspace_shares", ["status"])
    op.create_index("ix_workspace_shares_account_id", "workspace_shares", ["account_id"])
    op.create_table(
        "workspace_share_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("share_id", sa.String(32), sa.ForeignKey("workspace_shares.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("note", sa.String(400), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_workspace_share_events_share_id", "workspace_share_events", ["share_id"])


def downgrade():
    op.drop_table("workspace_share_events")
    op.drop_table("workspace_shares")
