"""Resources a student saved to their plan, per role (migration 3f8a1c6d2e90).

resource_id is an id from the resource catalog, not a foreign key. Named PlanItemRecord because
app.schemas.resources.PlanItem is the API shape.
"""
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlanItemRecord(Base):
    __tablename__ = "plan_items"
    __table_args__ = (
        CheckConstraint("job_family IN ('software_engineer', 'data_analyst', 'ai_engineer')",
                        name="ck_plan_items_job_family"),
        CheckConstraint("status IN ('saved', 'done')", name="ck_plan_items_status"),
        CheckConstraint("(status = 'done') = (done_at IS NOT NULL)", name="ck_plan_items_done_at"),
        CheckConstraint("btrim(resource_id) <> ''", name="ck_plan_items_resource_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    job_family: Mapped[str] = mapped_column(Text, primary_key=True)
    resource_id: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str] = mapped_column(Text, server_default=text("'saved'"), nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
