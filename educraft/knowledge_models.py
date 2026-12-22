from sqlalchemy import ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[str] = mapped_column(String(70), primary_key=True)
    title: Mapped[str] = mapped_column(String(180))
    organization: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(20))
    region: Mapped[str] = mapped_column(String(20))
    edition: Mapped[str] = mapped_column(String(80))
    url: Mapped[str] = mapped_column(String(2083))
    file_format: Mapped[str] = mapped_column(String(5))
    page_count: Mapped[int | None]
    sha256: Mapped[str] = mapped_column(String(64))
    effect_note: Mapped[str] = mapped_column(String(200))
    imported_at: Mapped[str] = mapped_column(String(40))
    source_profile: Mapped[dict | None] = mapped_column(JSON)


class KnowledgePassage(Base):
    __tablename__ = "knowledge_passages"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    entry_key: Mapped[str] = mapped_column(String(100), unique=True)
    section: Mapped[str] = mapped_column(String(180))
    stage: Mapped[str] = mapped_column(String(12))
    body: Mapped[str] = mapped_column(Text)
    pdf_page: Mapped[int | None]
    print_page: Mapped[str | None] = mapped_column(String(20))
    anchor: Mapped[str | None] = mapped_column(String(150))
    search_text: Mapped[str] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(12))
    reviewed_at: Mapped[str | None] = mapped_column(String(40))
    reviewed_by: Mapped[str | None] = mapped_column(String(60))


class KnowledgeCheck(Base):
    __tablename__ = "knowledge_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    checked_at: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(String(200))
    observed_sha256: Mapped[str | None] = mapped_column(String(64))


class KnowledgeMonitor(Base):
    __tablename__ = "knowledge_monitors"

    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), primary_key=True)
    interval_hours: Mapped[int]
    next_check: Mapped[str] = mapped_column(String(40), index=True)


class PolicyReview(Base):
    __tablename__ = "knowledge_policy_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    classification: Mapped[str] = mapped_column(String(20))
    basis: Mapped[str] = mapped_column(String(400))
    basis_url: Mapped[str] = mapped_column(String(2083))
    reviewer: Mapped[str] = mapped_column(String(60))
    reviewed_at: Mapped[str] = mapped_column(String(40))


class EmbeddingSettings(Base):
    __tablename__ = "embedding_settings"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str] = mapped_column(String(120))


class TrustReview(Base):
    __tablename__ = "knowledge_trust_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    classification: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(400))
    basis_url: Mapped[str] = mapped_column(String(2083))
    reviewer: Mapped[str] = mapped_column(String(60))
    reviewed_at: Mapped[str] = mapped_column(String(40))


class KnowledgeVector(Base):
    __tablename__ = "knowledge_vectors"

    model_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    passage_id: Mapped[int] = mapped_column(ForeignKey("knowledge_passages.id", ondelete="CASCADE"), primary_key=True)
    source_hash: Mapped[str] = mapped_column(String(64))
    unit_vector: Mapped[list] = mapped_column(JSON)
