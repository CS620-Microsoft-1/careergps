"""Saved action plans: named snapshots of a suggested plan (app/services/saved_plans.py).

The browser sends the suggested plan it shows (title, summary, steps with the mentor's reasons). It is the
student's own copy, shown only to them, so it is checked for shape and the catalog, not re-built.
Status and progress are computed from plan_items on every read.
"""
from typing import Literal, Self
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.saved_plan import SUMMARY_MAX, TITLE_MAX
from app.schemas.action_plans import MAX_SELECTED_GAPS, ActionPlanMode, ActionPlanSource
from app.schemas.resources import Plan, Resource
from app.schemas.skill_gap_web import JobFamily
from app.services.certifications.ranking import MAX_GAPS

# Both modes target at most 8 gaps: the top gaps (full) or the student's picks (selected).
MAX_PLAN_GAPS = max(MAX_GAPS, MAX_SELECTED_GAPS)
MAX_STEPS = 20
MAX_ALONGSIDE = 10
REASON_MAX = 500
SkillId = Field(min_length=1, max_length=100)

# not_started: nothing done; in_progress: some done; completed: every step done. Archiving is separate.
SavedPlanStatus = Literal["not_started", "in_progress", "completed"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── Request (browser → API) ─────────────────────────────────────────────────────────────────────


class SavedPlanItemIn(_Strict):
    resource_id: str = Field(min_length=1, max_length=200)
    skill_ids: list[str] = Field(min_length=1, max_length=MAX_PLAN_GAPS)
    # The mentor's sentence; "" when there is none (rule plan, filled-in step).
    reason: str = Field(default="", max_length=REASON_MAX)


class SavedPlanCreate(_Strict):
    job_family: JobFamily
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    summary: str = Field(default="", max_length=SUMMARY_MAX)
    mode: ActionPlanMode
    # The gaps the plan was built for, highest priority first.
    skill_ids: list[str] = Field(min_length=1, max_length=MAX_PLAN_GAPS)
    source: ActionPlanSource
    skill_gap_run_id: uuid.UUID
    steps: list[SavedPlanItemIn] = Field(min_length=1, max_length=MAX_STEPS)
    alongside: list[SavedPlanItemIn] = Field(default_factory=list, max_length=MAX_ALONGSIDE)

    @field_validator("title", "summary")
    @classmethod
    def _trim(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.title:
            raise ValueError("A saved plan needs a title")
        if len(set(self.skill_ids)) != len(self.skill_ids):
            raise ValueError("Each gap can appear once")
        items = [*self.steps, *self.alongside]
        if len({item.resource_id for item in items}) != len(items):
            raise ValueError("A resource can appear only once in a saved plan")
        gaps = set(self.skill_ids)
        if any(not set(item.skill_ids) <= gaps for item in items):
            raise ValueError("Each step must close gaps the plan was built for")
        return self


class SavedPlanUpdate(_Strict):
    archived: bool


# ── Response (API → browser) ────────────────────────────────────────────────────────────────────


class SavedPlanSummary(BaseModel):
    """One card in the Saved plans list."""

    id: uuid.UUID
    job_family: JobFamily
    title: str
    summary: str
    mode: ActionPlanMode
    skill_ids: list[str]
    source: ActionPlanSource
    saved_at: str
    archived_at: str | None
    # Steps and alongside items still in the catalog, and how many of them are done in plan_items.
    done: int
    total: int
    percent: int
    status: SavedPlanStatus


class SavedPlanItem(BaseModel):
    resource_id: str
    skill_ids: list[str]
    reason: str
    # None when the resource has left the catalog; it is then not counted in the progress.
    resource: Resource | None
    done: bool


class SavedPlanDetail(SavedPlanSummary):
    skill_gap_run_id: uuid.UUID
    steps: list[SavedPlanItem]
    alongside: list[SavedPlanItem]


class SavedPlanCreated(BaseModel):
    saved_plan: SavedPlanSummary
    # The student's saved resources after the plan's were added, like PUT /plan/suggested returns.
    plan: Plan


class SavedPlanList(BaseModel):
    job_family: JobFamily
    # Newest first, archived ones included (archived_at set).
    saved_plans: list[SavedPlanSummary]
