"""Store teacher-owned original files and bounded extraction previews."""

from alembic import op
import sqlalchemy as sa


revision = "0014_private_materials"
down_revision = "0013_source_trust"


def upgrade():
    op.create_table(
        "private_materials",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("kind", sa.String(6), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(300), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("account_id", "sha256", name="uq_private_material_account_digest"),
        sa.CheckConstraint("size > 0 AND size <= 6291456", name="private_material_size"),
    )
    op.create_index("ix_private_materials_account_id", "private_materials", ["account_id"])


def downgrade():
    op.drop_table("private_materials")
