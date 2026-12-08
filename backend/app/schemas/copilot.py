"""Bounded conversation inputs, tool arguments and chat replies."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.resources import ResourceType
from app.schemas.skill_gap_web import JobFamily

MAX_CONTEXT_CHARACTERS = 24_000
ResumeSection = Literal["technical_skills", "education", "work_experience", "research_experience", "projects"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ChatTurn(Contract):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=8000)


class CopilotSource(Contract):
    id: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=200)
    excerpt: str = Field(min_length=1, max_length=4000)


class CopilotRequest(Contract):
    question: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    jobFamily: JobFamily | None = None
    # Untrusted UI selector only; the reader rechecks owner, direction and current resume/hash.
    reportId: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None = None

    @model_validator(mode="after")
    def bounded_context(self):
        if len(self.question) + sum(len(turn.text) for turn in self.history) > MAX_CONTEXT_CHARACTERS:
            raise ValueError("Conversation context exceeds 24,000 characters.")
        if self.reportId is not None and self.jobFamily is None:
            raise ValueError("Select a career direction before choosing a saved report.")
        return self


class ReadOnlyAgentAnswer(Contract):
    text: str = Field(min_length=1, max_length=8000)
    source_ids: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=8)


class ResumeReadArguments(Contract):
    sections: list[ResumeSection] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unique_sections(self):
        if len(set(self.sections)) != len(self.sections):
            raise ValueError("Choose each resume section only once.")
        return self


class SelectedRoleReadArguments(Contract):
    pass


class CatalogReadArguments(Contract):
    query: str = Field(min_length=1, max_length=300)


class SchoolCourseReadArguments(Contract):
    school: str = Field(min_length=1, max_length=250)
    course_code: str = Field(min_length=1, max_length=100)


CatalogText = Annotated[str, Field(min_length=1, max_length=250)]


class PublicCatalogQuery(Contract):
    operation: Literal["list", "count", "group", "compare"]
    types: list[ResourceType] = Field(default_factory=list, max_length=5, description="Empty for all resource types.")
    school: CatalogText | None = None
    provider: CatalogText | None = None
    skill: CatalogText | None = None
    role: JobFamily | None = Field(default=None, description="Filter by a role only when the question asks for it.")
    query: CatalogText | None = Field(default=None, description="Search terms for catalog entries.")
    level: CatalogText | None = None
    cost: Literal["free", "free_to_audit", "paid"] | None = None
    max_hours: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    credits: int | None = Field(default=None, ge=1, le=30, description="A recorded course credit load.")
    group_by: Literal["type", "school", "provider", "level"] | None = None
    items: list[CatalogText] = Field(default_factory=list, max_length=4,
                                     description="For compare, 2–4 distinct titles, IDs or course codes. Otherwise [].")
    offset: int = Field(default=0, ge=0, description="Start at 0 for the first page.")
    limit: int = Field(default=10, ge=1, le=20, description="Page size 1–20. Use 10 unless asked for another size.")

    @model_validator(mode="after")
    def check_operation(self):
        if (self.operation == "group") != (self.group_by is not None):
            raise ValueError("Choose a grouping field for a group query only.")
        if self.operation == "compare":
            if len(self.items) < 2 or len({item.casefold() for item in self.items}) != len(self.items):
                raise ValueError("Choose two to four distinct comparison items.")
        elif self.items:
            raise ValueError("Item selectors belong to a comparison.")
        return self


class CopilotCapabilities(Contract):
    dataReadsEnabled: bool


class CopilotReply(Contract):
    text: str = Field(min_length=1, max_length=8000)
    sources: list[CopilotSource] = Field(default_factory=list, max_length=8)
    mode: Literal["foundry_chat"] = "foundry_chat"
    jobFamily: JobFamily | None
