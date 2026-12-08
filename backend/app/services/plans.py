"""Saved resources per student and role, in plan_items.

Each write adds its audit row to the same session, so the change and its record commit together.
position is set only by save_suggested: the steps of the latest suggested action plan, 1..n.
"""
import uuid

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import PlanItemRecord
from app.services import audit


def _item(row: PlanItemRecord) -> dict:
    return {"resource_id": row.resource_id, "status": row.status, "saved_at": row.saved_at.isoformat(),
            "done_at": row.done_at.isoformat() if row.done_at else None, "position": row.position}


def items(session: Session, user_id: uuid.UUID, family: str) -> list[dict]:
    rows = session.scalars(select(PlanItemRecord)
                           .where(PlanItemRecord.user_id == user_id, PlanItemRecord.job_family == family)
                           .order_by(PlanItemRecord.saved_at, PlanItemRecord.resource_id))
    return [_item(row) for row in rows]


def set_status(session: Session, user_id: uuid.UUID, family: str, resource_id: str, status: str) -> dict:
    """Save a resource, or change its status. saved_at stays from the first save; marking done again
    keeps the first done_at, and "saved" clears it. An existing position is kept."""
    statement = insert(PlanItemRecord).values(user_id=user_id, job_family=family, resource_id=resource_id,
                                              status=status, done_at=func.now() if status == "done" else None)
    statement = statement.on_conflict_do_update(
        index_elements=["user_id", "job_family", "resource_id"],
        set_={"status": statement.excluded.status,
              "done_at": case((statement.excluded.status == "done", func.coalesce(PlanItemRecord.done_at, func.now())),
                              else_=None)})
    item = _item(session.execute(statement.returning(PlanItemRecord)).scalar_one())
    audit.record(session, "plan.item_saved", user_id=user_id, target=("resource", resource_id),
                 details={"job_family": family, "status": status})
    session.commit()
    return item


def save_suggested(session: Session, user_id: uuid.UUID, family: str, steps: list[str],
                   alongside: list[str]) -> list[dict]:
    """Add a suggested action plan in one transaction. Its steps get positions 1..n in order; every other
    item of the role loses its position, so an earlier suggested plan no longer sorts ahead. Items already
    saved keep their status, so done items stay done."""
    apply_order(session, user_id, family, steps, alongside)
    audit.record(session, "plan.suggested_saved", user_id=user_id,
                 details={"job_family": family, "steps": len(steps), "alongside": len(alongside)})
    session.commit()
    return items(session, user_id, family)


def apply_order(session: Session, user_id: uuid.UUID, family: str, steps: list[str], alongside: list[str]) -> None:
    """save_suggested without its audit row or commit, so adding a saved plan's steps
    (app.services.saved_plans.follow) records its own audit row in the same transaction."""
    owned = (PlanItemRecord.user_id == user_id, PlanItemRecord.job_family == family)
    session.execute(update(PlanItemRecord).where(*owned, PlanItemRecord.position.is_not(None)).values(position=None))
    session.execute(insert(PlanItemRecord)
                    .values([{"user_id": user_id, "job_family": family, "resource_id": resource_id}
                             for resource_id in [*steps, *alongside]])
                    .on_conflict_do_nothing(index_elements=["user_id", "job_family", "resource_id"]))
    order = {resource_id: index for index, resource_id in enumerate(steps, start=1)}
    session.execute(update(PlanItemRecord).where(*owned, PlanItemRecord.resource_id.in_(steps))
                    .values(position=case(order, value=PlanItemRecord.resource_id)))


def remove(session: Session, user_id: uuid.UUID, family: str, resource_id: str) -> None:
    removed = session.execute(delete(PlanItemRecord)
                              .where(PlanItemRecord.user_id == user_id, PlanItemRecord.job_family == family,
                                     PlanItemRecord.resource_id == resource_id)
                              .returning(PlanItemRecord.resource_id)).scalar_one_or_none()
    if removed is not None:
        audit.record(session, "plan.item_removed", user_id=user_id, target=("resource", resource_id),
                     details={"job_family": family})
        session.commit()
