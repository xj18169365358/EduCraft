from sqlalchemy import ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class TeachingCase(Base):
    __tablename__ = "teaching_cases"
    __table_args__ = (UniqueConstraint("account_id", "template_key", name="uq_teaching_case_template"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    template_key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(120))
    current_version: Mapped[int]


class TeachingChainVersion(Base):
    __tablename__ = "teaching_chain_versions"

    case_id: Mapped[int] = mapped_column(ForeignKey("teaching_cases.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    saved_at: Mapped[str] = mapped_column(String(40))
    chain: Mapped[dict] = mapped_column(JSON)
