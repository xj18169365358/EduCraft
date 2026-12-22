from sqlalchemy import ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class LessonPlan(Base):
    __tablename__ = "lesson_plans"
    __table_args__ = (UniqueConstraint("account_id", "template_key", name="uq_plan_template"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    template_key: Mapped[str] = mapped_column(String(50))
    current_version: Mapped[int]


class LessonPlanVersion(Base):
    __tablename__ = "lesson_plan_versions"

    plan_id: Mapped[int] = mapped_column(ForeignKey("lesson_plans.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    saved_at: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSON)
    evidence: Mapped[dict] = mapped_column(JSON)
