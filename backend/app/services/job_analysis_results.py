"""Job analysis results in the database, and which postings the weekly run analyzes next.

- DatabaseResults is the pipeline's results destination: save() replaces one posting's analysis
  (job_postings_analyses and its five lists) in one transaction; record_failure() excludes the
  posting while its text is unchanged.
- select_batch() picks each run's postings: at most PER_ROLE new or changed postings per role, newest
  first and spread across companies, from those first seen in the last WINDOW_DAYS. Agent cost per
  run is therefore fixed (3 roles x PER_ROLE) however large the ingest grows, and every weekly run
  adds the newest postings; demand statistics use the most recent analyses per role. Postings
  already analyzed at their current text cost nothing, and a posting with the same title and
  description as one already analyzed is recorded as its duplicate instead.
"""
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    JobAnalysisCompensation,
    JobAnalysisCondition,
    JobAnalysisExclusion,
    JobAnalysisLocation,
    JobAnalysisQualification,
    JobAnalysisResponsibility,
    JobPosting,
    JobPostingAnalysis,
)
from app.services import audit
from app.services.job_posting_analysis_agent import AGENT_VERSION
from app.services.job_posting_analysis_pipeline import focus_family

PER_ROLE = 50  # Agent calls per role per run (the workflow runs weekly)
WINDOW_DAYS = 90

# Output list -> table, and the item fields kept besides value and evidence.
_LISTS = (
    ("locations", JobAnalysisLocation, ()),
    ("responsibilities", JobAnalysisResponsibility, ()),
    ("qualifications", JobAnalysisQualification, ("level", "categories")),
    ("job_conditions", JobAnalysisCondition, ("type",)),
    ("compensation", JobAnalysisCompensation, ("type", "minimum", "maximum", "currency", "interval", "applies_to")),
)


def analysis_rows(data: dict) -> tuple[dict, list[tuple[type, dict]]]:
    """A validated v13 result as the parent row's values and its child rows, in output order."""
    parent = {
        "job_family": data["job_family"], "seniority": data["seniority"],
        "role_overview": data["role_overview"]["value"], "role_overview_evidence": data["role_overview"]["evidence"],
        "benefits": data["benefits"], "other_relevant_information": data["other_relevant_information"],
    }
    children = []
    for name, model, extra in _LISTS:
        for position, item in enumerate(data[name]):
            values = {"position": position, "value": item["value"], "evidence": item["evidence"]}
            for key in extra:
                # JSON numbers become exact Numeric values (100000.5 stays 100000.5).
                values[key] = Decimal(str(item[key])) if key in ("minimum", "maximum") and item[key] is not None else item[key]
            children.append((model, values))
    return parent, children


def save_result(session: Session, posting: dict, data: dict, *, agent_version: str, analyzed_at: datetime) -> None:
    """Replace the posting's analysis and clear any exclusion; commit."""
    job_id = uuid.UUID(posting["id"])
    parent, children = analysis_rows(data)
    # Child rows go with the parent (ON DELETE CASCADE).
    session.execute(delete(JobPostingAnalysis).where(JobPostingAnalysis.job_posting_id == job_id))
    session.execute(delete(JobAnalysisExclusion).where(JobAnalysisExclusion.job_posting_id == job_id))
    session.add(JobPostingAnalysis(job_posting_id=job_id, source_content_hash=posting["content_hash"],
                                   agent_version=agent_version, analyzed_at=analyzed_at, **parent))
    session.flush()
    session.add_all(model(job_posting_id=job_id, **values) for model, values in children)
    session.commit()


def exclude(session: Session, job_posting_id: uuid.UUID | str, reason: str, content_hash: str, *,
            duplicate_of: uuid.UUID | str | None = None, error_message: str | None = None) -> None:
    """Add or replace an exclusion. The caller commits."""
    values = {"reason": reason, "source_content_hash": content_hash, "error_message": error_message,
              "duplicate_of": uuid.UUID(str(duplicate_of)) if duplicate_of is not None else None,
              "recorded_at": func.now()}
    statement = insert(JobAnalysisExclusion).values(job_posting_id=uuid.UUID(str(job_posting_id)), **values)
    session.execute(statement.on_conflict_do_update(index_elements=["job_posting_id"], set_=values))


def record_run(session: Session, counts: dict) -> None:
    """One audit row per weekly run with its counts (like postings.ingested); commit."""
    audit.record(session, "job_analysis.ran", details=counts)
    session.commit()


class DatabaseResults:
    """The pipeline's results destination; each call uses its own short session."""

    def __init__(self, session_factory: Callable[[], Session] | None = None, *,
                 agent_version: str = AGENT_VERSION) -> None:
        self._session_factory = session_factory
        self.agent_version = agent_version  # stored on each result, e.g. "job-analysis-agent 1"

    def _session(self) -> Session:
        if self._session_factory is None:
            from app.db.session import SessionLocal  # Lazy: importing it needs DATABASE_URL.

            self._session_factory = SessionLocal
        return self._session_factory()

    def save(self, posting: dict, data: dict) -> None:
        with self._session() as session:
            save_result(session, posting, data, agent_version=self.agent_version, analyzed_at=datetime.now(UTC))

    def record_failure(self, posting: dict, message: str) -> None:
        with self._session() as session:
            exclude(session, posting["id"], "failed", posting["content_hash"], error_message=message)
            session.commit()


@dataclass(frozen=True)
class WindowPosting:
    """One posting first seen inside the window, with what is already known about it."""

    id: uuid.UUID
    title: str
    company_slug: str
    first_seen_at: datetime
    content_hash: str
    dedup_key: str  # same lowercased title and description -> same key
    analyzed: bool = False
    analyzed_hash: str | None = None
    excluded_hash: str | None = None


@dataclass
class Plan:
    chosen: list[tuple[uuid.UUID, str]] = field(default_factory=list)  # (posting id, role), roles interleaved
    duplicates: list[tuple[WindowPosting, uuid.UUID]] = field(default_factory=list)  # (posting, duplicate_of)
    counts: Counter = field(default_factory=Counter)  # analyzed postings per role before this run


def plan_batch(rows: Iterable[WindowPosting], *, per_role: int = PER_ROLE) -> Plan:
    """Choose this run's postings. No database: select_batch() supplies the rows.

    Each role gets per_role analyses: new postings first, one company at a time, newest first, so a
    company with many openings can't take the whole budget; then, with any budget left, postings
    analyzed at an older text (boards edit postings often, and refreshing them first starved new
    ones). An excluded posting is skipped while its text is unchanged.
    """
    plan = Plan()
    holders: dict[str, uuid.UUID] = {}
    stale: dict[str, list[WindowPosting]] = defaultdict(list)
    candidates: dict[str, list[WindowPosting]] = defaultdict(list)
    for row in rows:
        family = focus_family(row.title)
        if family is None:
            continue
        if row.analyzed:
            plan.counts[family] += 1
            holders.setdefault(row.dedup_key, row.id)
            if row.analyzed_hash != row.content_hash:
                stale[family].append(row)
        elif row.excluded_hash != row.content_hash:
            candidates[family].append(row)

    picked: dict[str, list[tuple[uuid.UUID, str]]] = {}
    for family in sorted(set(candidates) | set(stale)):
        picked[family] = []
        remaining = per_role
        rank: Counter = Counter()
        ordered = []
        for row in sorted(candidates[family], key=lambda row: (row.first_seen_at, row.id), reverse=True):
            ordered.append((rank[row.company_slug], row))
            rank[row.company_slug] += 1
        ordered.sort(key=lambda pair: pair[0])  # stable: newest first within each round
        for _, row in ordered:
            if row.dedup_key in holders:
                plan.duplicates.append((row, holders[row.dedup_key]))
            elif remaining > 0:
                picked[family].append((row.id, family))
                holders[row.dedup_key] = row.id
                remaining -= 1
        refresh = sorted(stale[family], key=lambda row: (row.first_seen_at, row.id), reverse=True)[:remaining]
        picked[family] += [(row.id, family) for row in refresh]

    # Alternate roles so a --max-jobs cut stays balanced.
    queues = [picked[family] for family in sorted(picked)]
    while any(queues):
        for queue in queues:
            if queue:
                plan.chosen.append(queue.pop(0))
    return plan


def select_batch(session: Session, *, per_role: int = PER_ROLE, window_days: int = WINDOW_DAYS,
                 now: datetime | None = None) -> Plan:
    """Read the window, record its duplicates (committed), and return the plan."""
    since = (now or datetime.now(UTC)) - timedelta(days=window_days)
    query = (
        select(JobPosting.id, JobPosting.title, JobPosting.company_slug, JobPosting.first_seen_at,
               JobPosting.content_hash,
               func.md5(func.concat(func.lower(JobPosting.title), "\n", JobPosting.description_text)).label("dedup_key"),
               JobPostingAnalysis.job_posting_id.is_not(None).label("analyzed"),
               JobPostingAnalysis.source_content_hash.label("analyzed_hash"),
               JobAnalysisExclusion.source_content_hash.label("excluded_hash"))
        .outerjoin(JobPostingAnalysis, JobPostingAnalysis.job_posting_id == JobPosting.id)
        .outerjoin(JobAnalysisExclusion, JobAnalysisExclusion.job_posting_id == JobPosting.id)
        .where(JobPosting.first_seen_at >= since,
               # Cheap superset of focus_family(); the exact title check runs in plan_batch.
               or_(JobPosting.title.ilike("%engineer%"), JobPosting.title.ilike("%analyst%")))
    )
    plan = plan_batch((WindowPosting(**row._asdict()) for row in session.execute(query)), per_role=per_role)
    for row, holder in plan.duplicates:
        exclude(session, row.id, "duplicate", row.content_hash, duplicate_of=holder)
    session.commit()
    return plan
