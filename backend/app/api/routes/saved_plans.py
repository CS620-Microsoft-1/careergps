"""Saved action plans: named snapshots of a suggested plan, with status and progress (app.services.saved_plans).

Progress counts only resources still in the catalog for the student's school, like GET /plan shows.
Another student's plan id is a plain 404.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_db_user, get_db
from app.models import User
from app.schemas.resources import Plan, Resource
from app.schemas.saved_plans import (
    SavedPlanCreate, SavedPlanDetail, SavedPlanItem, SavedPlanList, SavedPlanSummary, SavedPlanUpdate,
)
from app.schemas.skill_gap_web import JobFamily
from app.services import plans, saved_plans
from app.services.resources import resources_for

router = APIRouter(prefix="/plan/saved", tags=["saved-plans"])
NOT_FOUND = "Saved plan not found"


def _catalog(family: str, user: User) -> dict[str, dict]:
    return {entry["id"]: entry for entry in resources_for(family, user.university)}


def _done(db: Session, user: User, family: str) -> set[str]:
    return {item["resource_id"] for item in plans.items(db, user.id, family) if item["status"] == "done"}


def _summary(saved_plan: dict, done: set[str], available: dict[str, dict]) -> SavedPlanSummary:
    return SavedPlanSummary.model_validate({**saved_plan, **saved_plans.progress(saved_plan, done, available)})


def _found(saved_plan: dict | None) -> dict:
    if saved_plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return saved_plan


@router.post("", response_model=SavedPlanSummary, status_code=status.HTTP_201_CREATED)
def save_plan(data: SavedPlanCreate, user: User = Depends(get_current_db_user),
              db: Session = Depends(get_db)) -> SavedPlanSummary:
    """Save a suggested plan as a snapshot only. The student's plan is unchanged: "Add all to my plan"
    (PUT /plan/suggested) or POST /plan/saved/{id}/follow adds the steps."""
    available = _catalog(data.job_family, user)
    if any(item.resource_id not in available for item in [*data.steps, *data.alongside]):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found for this role")
    saved_plan = saved_plans.create(db, user.id, data.model_dump(mode="json"))
    # Steps already on the plan and done count straight away.
    return _summary(saved_plan, _done(db, user, data.job_family), available)


@router.get("", response_model=SavedPlanList)
def list_saved_plans(job_family: JobFamily, user: User = Depends(get_current_db_user),
                     db: Session = Depends(get_db)) -> SavedPlanList:
    available = _catalog(job_family, user)
    done = _done(db, user, job_family)
    return SavedPlanList(job_family=job_family, saved_plans=[_summary(saved_plan, done, available)
                                                             for saved_plan in saved_plans.list_for(db, user.id, job_family)])


@router.get("/{plan_id}", response_model=SavedPlanDetail)
def read_saved_plan(plan_id: uuid.UUID, user: User = Depends(get_current_db_user),
                    db: Session = Depends(get_db)) -> SavedPlanDetail:
    """One plan with its steps in order, each with its resource card (None if it left the catalog)."""
    saved_plan = _found(saved_plans.get(db, user.id, plan_id))
    available = _catalog(saved_plan["job_family"], user)
    done = _done(db, user, saved_plan["job_family"])

    def detail(item: dict) -> SavedPlanItem:
        entry = available.get(item["resource_id"])
        return SavedPlanItem(**item, resource=Resource.model_validate(entry) if entry else None,
                             done=item["resource_id"] in done)

    return SavedPlanDetail(**_summary(saved_plan, done, available).model_dump(),
                           skill_gap_run_id=saved_plan["skill_gap_run_id"],
                           steps=[detail(item) for item in saved_plan["steps"]],
                           alongside=[detail(item) for item in saved_plan["alongside"]])


@router.patch("/{plan_id}", response_model=SavedPlanSummary)
def update_saved_plan(plan_id: uuid.UUID, data: SavedPlanUpdate, user: User = Depends(get_current_db_user),
                      db: Session = Depends(get_db)) -> SavedPlanSummary:
    """Archive a plan (hidden under Archived) or restore it."""
    saved_plan = _found(saved_plans.set_archived(db, user.id, plan_id, data.archived))
    family = saved_plan["job_family"]
    return _summary(saved_plan, _done(db, user, family), _catalog(family, user))


@router.post("/{plan_id}/follow", response_model=Plan)
def follow_saved_plan(plan_id: uuid.UUID, user: User = Depends(get_current_db_user),
                      db: Session = Depends(get_db)) -> Plan:
    """Add this plan's steps to the student's plan, in its order ("Add to my plan"). Returns the whole plan."""
    saved_plan = _found(saved_plans.get(db, user.id, plan_id))
    family = saved_plan["job_family"]
    available = _catalog(family, user)
    try:
        _found(saved_plans.follow(db, user.id, plan_id, available))
    except saved_plans.NothingToFollow as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    return Plan(job_family=family,
                items=[item for item in plans.items(db, user.id, family) if item["resource_id"] in available])


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_plan(plan_id: uuid.UUID, user: User = Depends(get_current_db_user),
                      db: Session = Depends(get_db)) -> None:
    """Delete the snapshot only; the saved resources and their done state stay."""
    if not saved_plans.remove(db, user.id, plan_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
