"""Action plans a student saved as named snapshots, several per role (migration 7d3e9a1c5b28).

A snapshot never changes after it is saved, so its steps are JSONB lists of
{resource_id, skill_ids, reason} in order rather than a child table. Status and progress are not stored:
they come from the done state in plan_items, so they can't drift from it.

skill_gap_run_id is provenance only, not a foreign key: runs go with their résumé, and a saved plan
outlives a new résumé upload. Deleting the account deletes its saved plans.
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

TITLE_MAX = 200
SUMMARY_MAX = 1000


class SavedPlanRecord(Base):
    __tablename__ = "saved_plans"
    __table_args__ = (
        CheckConstraint("job_family IN ('software_engineer', 'data_analyst', 'ai_engineer')",
                        name="ck_saved_plans_job_family"),
        CheckConstraint("mode IN ('full', 'selected')", name="ck_saved_plans_mode"),
        CheckConstraint("source IN ('agent', 'rules')", name="ck_saved_plans_source"),
        CheckConstraint(f"btrim(title) <> '' AND char_length(title) <= {TITLE_MAX}", name="ck_saved_plans_title"),
        CheckConstraint(f"char_length(summary) <= {SUMMARY_MAX}", name="ck_saved_plans_summary"),
        CheckConstraint("cardinality(skill_ids) >= 1", name="ck_saved_plans_skill_ids"),
        CheckConstraint("jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) >= 1",
                        name="ck_saved_plans_steps"),
        CheckConstraint("jsonb_typeof(alongside) = 'array'", name="ck_saved_plans_alongside"),
        Index("ix_saved_plans_user_family_saved_at", "user_id", "job_family", text("saved_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_family: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    # "full": the student's top gaps; "selected": the gaps they picked.
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    # The gaps the plan was built for, highest priority first.
    skill_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    # "agent": the action plan Agent built it; "rules": the rule planner fallback.
    source: Mapped[str] = mapped_column(Text, nullable=False)
    skill_gap_run_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    steps: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    alongside: Mapped[list[dict]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"), nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Set when the student archives the plan; NULL while it is shown.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
