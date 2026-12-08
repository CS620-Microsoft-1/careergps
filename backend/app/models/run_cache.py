"""Paid Agent answers cached per Skill Gap run (migration 5c2e8f1a9d47; app.services.run_cache).

kind is "project_picks" (key "") or "action_plan" (key: sha256 of everything the plan depends on).
Deleting the run, or its résumé or account, deletes its rows.
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RunCacheRecord(Base):
    __tablename__ = "run_cache"
    __table_args__ = (
        CheckConstraint("kind IN ('project_picks', 'action_plan')", name="ck_run_cache_kind"),
        CheckConstraint("jsonb_typeof(value) = 'object'", name="ck_run_cache_value_object"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("skill_gap_runs.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
