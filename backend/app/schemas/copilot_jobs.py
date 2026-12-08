"""Public, bounded selectors for stored job postings and the career-direction snapshot."""
from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.schemas.copilot import CatalogText, Contract
from app.schemas.market import EmploymentType, WorkplaceType
from app.schemas.skill_gap_web import JobFamily


class JobPostingQuery(Contract):
    operation: Literal["count", "list", "group", "detail", "compare"]
    company: CatalogText | None = None
    title: CatalogText | None = None
    location: CatalogText | None = None
    country: Annotated[str, Field(min_length=2, max_length=2, description="ISO two-letter country code.")] | None = None
    workplace_type: WorkplaceType | None = None
    employment_type: EmploymentType | None = None
    status: Literal["open", "closed"] | None = Field(default=None, description="Null includes both recorded statuses.")
    role: JobFamily | None = Field(default=None, description="Role classification from an existing analysis.")
    seniority: Literal["intern", "new_grad", "entry_level", "mid_level", "senior", "staff", "senior_staff",
                       "principal", "manager", "multiple_levels"] | None = None
    qualification: CatalogText | None = Field(default=None, description="Text recorded in a saved job qualification.")
    qualification_level: Literal["required", "preferred", "unspecified"] | None = None
    analysis_status: Literal["available", "missing", "current", "stale", "unknown"] | None = None
    first_seen_from: date | None = Field(default=None, description="Inclusive UTC first-seen date, YYYY-MM-DD.")
    first_seen_to: date | None = Field(default=None, description="Inclusive UTC first-seen date, YYYY-MM-DD.")
    days: int | None = Field(default=None, ge=1, le=3650,
                             description="Relative first-seen window in days; leave the two calendar dates null.")
    group_by: Literal["company", "location", "country", "workplace_type", "employment_type", "status",
                      "role", "seniority", "analysis_status"] | None = None
    items: list[Annotated[str, Field(min_length=1, max_length=2048)]] = Field(
        default_factory=list, max_length=2, description="One identifier for detail, two for compare. Otherwise [].")
    limit: int = Field(default=8, ge=1, le=20, description="Page size 1–20 for lists or groups; normally 8.")
    offset: int = Field(default=0, ge=0, description="Start at 0 for the first page.")

    @model_validator(mode="after")
    def check_selection(self):
        if (self.operation == "group") != (self.group_by is not None):
            raise ValueError("Choose a grouping field for group queries only.")
        if self.operation == "detail" and not self.items and self.title:
            # The title can identify the posting; company and the other filters still apply.
            self.items = [self.title]
        required_items = {"detail": 1, "compare": 2}.get(self.operation, 0)
        if len(self.items) != required_items or len(set(self.items)) != required_items:
            raise ValueError("Supply one item for detail or two distinct items for compare.")
        if self.days is not None and (self.first_seen_from is not None or self.first_seen_to is not None):
            raise ValueError("Choose either a relative window or calendar dates.")
        if self.first_seen_from and self.first_seen_to and self.first_seen_from > self.first_seen_to:
            raise ValueError("The start of the date window must precede its end.")
        return self


class MarketSnapshotQuery(Contract):
    roles: list[JobFamily] = Field(default_factory=list, max_length=3, description="Empty for all three roles.")
    skills: list[CatalogText] = Field(default_factory=list, max_length=8,
                                      description="Skill names or catalog IDs to compare. Empty for rankings.")
    metric: Literal["demand", "required", "preferred_only", "unspecified"] = Field(
        default="demand", description="Use demand (required plus preferred-only) unless a specific measure is requested.")
    limit: int = Field(default=5, ge=1, le=25, description="Per-role skill page size 1–25; normally 5.")
    offset: int = Field(default=0, ge=0, description="Per-role offset, normally 0.")
