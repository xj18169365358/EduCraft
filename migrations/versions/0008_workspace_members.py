"""Allow administrator, reviewer and teacher accounts in one local workspace."""

from alembic import op
import sqlalchemy as sa


revision = "0008_workspace_members"
down_revision = "0007_knowledge_profiles"


def upgrade():
    with op.batch_alter_table("accounts", recreate="always") as batch:
        batch.drop_constraint("one_local_account", type_="check")
        batch.add_column(sa.Column("login_name", sa.String(40), nullable=False, server_default="owner"))
        batch.add_column(sa.Column("role", sa.String(12), nullable=False, server_default="admin"))
        batch.add_column(sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.create_unique_constraint("uq_accounts_login_name", ["login_name"])
        batch.create_check_constraint("workspace_account_role", "role IN ('admin', 'reviewer', 'teacher')")


def downgrade():
    if op.get_bind().execute(sa.text("SELECT id FROM accounts WHERE id <> 1 LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade a workspace containing multiple accounts.")
    with op.batch_alter_table("accounts", recreate="always") as batch:
        batch.drop_constraint("workspace_account_role", type_="check")
        batch.drop_constraint("uq_accounts_login_name", type_="unique")
        batch.drop_column("enabled")
        batch.drop_column("role")
        batch.drop_column("login_name")
        batch.create_check_constraint("one_local_account", "id = 1")
