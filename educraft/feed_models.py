from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class KnowledgeFeed(Base):
    __tablename__ = "knowledge_feeds"
    __table_args__ = (UniqueConstraint("url", "method", "keyword", name="uq_knowledge_feed_scope"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(2083))
    method: Mapped[str] = mapped_column(String(8))
    keyword: Mapped[str] = mapped_column(String(100))
    hours: Mapped[int]
    next_check: Mapped[str | None] = mapped_column(String(40), index=True)
    last_check: Mapped[str | None] = mapped_column(String(40))
    last_success: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="unchecked")
    detail: Mapped[str] = mapped_column(String(300), default="")


class FeedCandidate(Base):
    __tablename__ = "knowledge_feed_candidates"
    __table_args__ = (UniqueConstraint("feed_id", "url", name="uq_feed_candidate_url"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    feed_id: Mapped[str] = mapped_column(ForeignKey("knowledge_feeds.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    url: Mapped[str] = mapped_column(String(2083))
    detected_at: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="detected")
    downloaded_at: Mapped[str | None] = mapped_column(String(40))
    digest: Mapped[str | None] = mapped_column(String(64))
    file_format: Mapped[str | None] = mapped_column(String(8))
    document_id: Mapped[str | None] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="SET NULL"))
    approved_at: Mapped[str | None] = mapped_column(String(40))
    approved_by: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str] = mapped_column(String(300), default="")
