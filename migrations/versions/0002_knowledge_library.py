"""Store versioned official documents, excerpts, and a Chinese search index."""

import sqlalchemy as sa
from alembic import op


revision = "0002_knowledge_library"
down_revision = "0001_local_workspace"


def upgrade():
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.String(70), primary_key=True),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("organization", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("subject", sa.String(20), nullable=False),
        sa.Column("region", sa.String(20), nullable=False),
        sa.Column("edition", sa.String(80), nullable=False),
        sa.Column("url", sa.String(2083), nullable=False),
        sa.Column("file_format", sa.String(5), nullable=False),
        sa.Column("page_count", sa.Integer()),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("effect_note", sa.String(200), nullable=False),
        sa.Column("imported_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "knowledge_passages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.String(70), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entry_key", sa.String(100), nullable=False, unique=True),
        sa.Column("section", sa.String(180), nullable=False),
        sa.Column("stage", sa.String(12), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("pdf_page", sa.Integer()),
        sa.Column("print_page", sa.String(20)),
        sa.Column("anchor", sa.String(150)),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(12), nullable=False),
        sa.Column("reviewed_at", sa.String(40)),
        sa.Column("reviewed_by", sa.String(60)),
        sa.CheckConstraint("review_status IN ('verified', 'pending')", name="knowledge_review_status"),
        sa.CheckConstraint("(pdf_page IS NOT NULL AND pdf_page > 0 AND anchor IS NULL) OR (pdf_page IS NULL AND anchor IS NOT NULL)",
                           name="knowledge_locator"),
    )
    op.create_index("ix_knowledge_passages_document_id", "knowledge_passages", ["document_id"])
    op.create_table(
        "knowledge_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.String(70), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("checked_at", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("detail", sa.String(200), nullable=False),
    )
    op.create_index("ix_knowledge_checks_document_id", "knowledge_checks", ["document_id"])
    op.execute("""
        CREATE VIRTUAL TABLE knowledge_fts USING fts5(
            search_text, content='knowledge_passages', content_rowid='id', tokenize='trigram'
        )
    """)
    op.execute("""
        CREATE TRIGGER knowledge_passages_insert AFTER INSERT ON knowledge_passages BEGIN
            INSERT INTO knowledge_fts(rowid, search_text) VALUES (new.id, new.search_text);
        END
    """)
    op.execute("""
        CREATE TRIGGER knowledge_passages_delete AFTER DELETE ON knowledge_passages BEGIN
            INSERT INTO knowledge_fts(knowledge_fts, rowid, search_text) VALUES ('delete', old.id, old.search_text);
        END
    """)
    op.execute("""
        CREATE TRIGGER knowledge_passages_update AFTER UPDATE OF search_text ON knowledge_passages BEGIN
            INSERT INTO knowledge_fts(knowledge_fts, rowid, search_text) VALUES ('delete', old.id, old.search_text);
            INSERT INTO knowledge_fts(rowid, search_text) VALUES (new.id, new.search_text);
        END
    """)


def downgrade():
    op.execute("DROP TRIGGER knowledge_passages_update")
    op.execute("DROP TRIGGER knowledge_passages_delete")
    op.execute("DROP TRIGGER knowledge_passages_insert")
    op.execute("DROP TABLE knowledge_fts")
    op.drop_table("knowledge_checks")
    op.drop_table("knowledge_passages")
    op.drop_table("knowledge_documents")
