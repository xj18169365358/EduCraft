from sqlalchemy import ForeignKey, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class TeachingAid(Base):
    __tablename__ = "teaching_aids"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    current_version: Mapped[int]


class TeachingAidVersion(Base):
    __tablename__ = "teaching_aid_versions"

    aid_id: Mapped[str] = mapped_column(ForeignKey("teaching_aids.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    saved_at: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSON)


class WorkspaceShare(Base):
    __tablename__ = "workspace_shares"
    __table_args__ = (UniqueConstraint("aid_id", "aid_version", name="uq_aid_shared_version"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    aid_id: Mapped[str] = mapped_column(ForeignKey("teaching_aids.id", ondelete="CASCADE"))
    aid_version: Mapped[int]
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(120))
    purpose: Mapped[str] = mapped_column(String(500))
    origin: Mapped[str] = mapped_column(String(16))
    permission: Mapped[str] = mapped_column(String(300))
    html: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), index=True)
    created_at: Mapped[str] = mapped_column(String(40))


class WorkspaceShareEvent(Base):
    __tablename__ = "workspace_share_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    share_id: Mapped[str] = mapped_column(ForeignKey("workspace_shares.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    action: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(String(400))
    created_at: Mapped[str] = mapped_column(String(40))
