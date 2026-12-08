"""Saved action plans in saved_plans: named snapshots of a suggested plan, several per student and role.

Saving a plan also adds its resources to plan_items (plans.apply_order, the same merge as "Add all"), in
one transaction with its audit row. Status and progress are never stored: progress() computes them from
the done state in plan_items, which is shared by every plan, so finishing a course counts in all of them.

Every function takes the owner's user id and finds nothing for anyone else's plan.
"""
import uuid
from collections.abc import Collection

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import SavedPlanRecord
from app.services import audit, plans


class NothingToFollow(ValueError):
    """None of the plan's steps is in the catalog any more."""


def _row(record: SavedPlanRecord) -> dict:
    return {"id": record.id, "job_family": record.job_family, "title": record.title, "summary": record.summary,
            "mode": record.mode, "skill_ids": list(record.skill_ids), "source": record.source,
            "skill_gap_run_id": record.skill_gap_run_id, "steps": list(record.steps),
            "alongside": list(record.alongside), "saved_at": record.saved_at.isoformat(),
            "archived_at": record.archived_at.isoformat() if record.archived_at else None}


def _ids(items: list[dict]) -> list[str]:
    return [item["resource_id"] for item in items]


def progress(saved_plan: dict, done_ids: Collection[str], available: Collection[str]) -> dict:
    """done, total, percent and status of a saved plan. Only resources still in the catalog count; a
    resource the student removed from their list counts as not done."""
    ids = [resource_id for resource_id in _ids([*saved_plan["steps"], *saved_plan["alongside"]])
           if resource_id in available]
    done = sum(resource_id in done_ids for resource_id in ids)
    total = len(ids)
    status = "not_started" if done == 0 else "completed" if done == total else "in_progress"
    return {"done": done, "total": total, "percent": round(done * 100 / total) if total else 0, "status": status}


def create(session: Session, user_id: uuid.UUID, data: dict) -> dict:
    """Save a plan and add its resources to the student's list (steps first, in order), together."""
    family = data["job_family"]
    record = session.execute(insert(SavedPlanRecord).values(user_id=user_id, **data)
                             .returning(SavedPlanRecord)).scalar_one()
    saved_plan = _row(record)
    plans.apply_order(session, user_id, family, _ids(data["steps"]), _ids(data["alongside"]))
    audit.record(session, "plan.saved", user_id=user_id, target=("saved_plan", saved_plan["id"]),
                 details={"job_family": family, "mode": data["mode"], "source": data["source"],
                          "steps": len(data["steps"]), "alongside": len(data["alongside"])})
    session.commit()
    return saved_plan


def list_for(session: Session, user_id: uuid.UUID, family: str) -> list[dict]:
    """The student's saved plans for a role, newest first, archived ones included."""
    records = session.scalars(select(SavedPlanRecord)
                              .where(SavedPlanRecord.user_id == user_id, SavedPlanRecord.job_family == family)
                              .order_by(SavedPlanRecord.saved_at.desc(), SavedPlanRecord.id))
    return [_row(record) for record in records]


def get(session: Session, user_id: uuid.UUID, plan_id: uuid.UUID) -> dict | None:
    record = session.scalars(select(SavedPlanRecord)
                             .where(SavedPlanRecord.id == plan_id, SavedPlanRecord.user_id == user_id)).one_or_none()
    return _row(record) if record else None


def set_archived(session: Session, user_id: uuid.UUID, plan_id: uuid.UUID, archived: bool) -> dict | None:
    """Archive or restore a plan. Archiving again keeps the first archived_at; only a change is recorded."""
    current = get(session, user_id, plan_id)
    if current is None:
        return None
    if (current["archived_at"] is not None) == archived:
        return current
    record = session.execute(update(SavedPlanRecord)
                             .where(SavedPlanRecord.id == plan_id, SavedPlanRecord.user_id == user_id)
                             .values(archived_at=func.now() if archived else None)
                             .returning(SavedPlanRecord)).scalar_one()
    audit.record(session, "plan.archived" if archived else "plan.unarchived", user_id=user_id,
                 target=("saved_plan", plan_id), details={"job_family": record.job_family})
    session.commit()
    return _row(record)


def follow(session: Session, user_id: uuid.UUID, plan_id: uuid.UUID, available: Collection[str]) -> dict | None:
    """Make this plan's order the current one again: re-add its resources still in the catalog and number its
    steps 1..n, like saving it did. Done items stay done. Raises NothingToFollow if no step is left."""
    saved_plan = get(session, user_id, plan_id)
    if saved_plan is None:
        return None
    steps = [resource_id for resource_id in _ids(saved_plan["steps"]) if resource_id in available]
    alongside = [resource_id for resource_id in _ids(saved_plan["alongside"]) if resource_id in available]
    if not steps:
        raise NothingToFollow("None of this plan's steps is available any more")
    family = saved_plan["job_family"]
    plans.apply_order(session, user_id, family, steps, alongside)
    audit.record(session, "plan.followed", user_id=user_id, target=("saved_plan", plan_id),
                 details={"job_family": family, "steps": len(steps), "alongside": len(alongside)})
    session.commit()
    return saved_plan


def remove(session: Session, user_id: uuid.UUID, plan_id: uuid.UUID) -> bool:
    """Delete the snapshot only: the saved resources and their done state stay in plan_items."""
    family = session.execute(delete(SavedPlanRecord)
                             .where(SavedPlanRecord.id == plan_id, SavedPlanRecord.user_id == user_id)
                             .returning(SavedPlanRecord.job_family)).scalar_one_or_none()
    if family is None:
        return False
    audit.record(session, "plan.deleted", user_id=user_id, target=("saved_plan", plan_id),
                 details={"job_family": family})
    session.commit()
    return True
