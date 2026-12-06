"""Read the report selected by Gaps through Copilot's guarded database session."""
from copy import deepcopy
import json
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Destination, Resume, SkillGapRunRecord
from app.schemas.skill_gap_web import JobFamily
from app.services.copilot.readonly import (
    CopilotReadOnlyError, ReadOnlyDatabaseSource, ResumeSnapshot, canonical_hash, confirmed_resume_data,
)
from app.services.skill_gaps.match import summarize_match

_RUN_ID = re.compile(r"[0-9a-f]{32}")
MAX_REPORT_CHARACTERS = 80_000
_TOP_FIELDS = ("policy_version", "calibration_status", "job_family", "metric", "core_skill_count",
               "module_count", "demand_snapshot_fingerprint", "priority_order", "unscored_skill_ids",
               "limitations", "mechanical_integrity_checked", "exact_quotes_checked",
               "semantic_evidence_verified", "agent_output_verified", "base_numeric_rubric",
               "source_lookup_scope", "unresolved_display_sources")
_SKILL_FIELDS = ("skill_id", "skill_name", "module_id", "module_name", "resume_evidence_strength",
                 "skill_gap", "skill_gap_grade", "demand", "demand_weight", "priority",
                 "calculation_state", "scoring_breakdown", "agent_assessment", "local_reference_check",
                 "evidence_verification")


def _project_report(report: dict) -> dict:
    skills = report.get("skills")
    if not isinstance(skills, list) or not skills or len(skills) > 100:
        raise ValueError("Invalid saved skills")
    identifiers = []
    selected = []
    for row in skills:
        if not isinstance(row, dict):
            raise ValueError("Invalid saved skill")
        identifier = row.get("skill_id")
        if not isinstance(identifier, str) or not identifier or identifier in identifiers:
            raise ValueError("Invalid or duplicate saved skill")
        identifiers.append(identifier)
        if not isinstance(row.get("skill_name"), str) or not isinstance(row.get("calculation_state"), str):
            raise ValueError("Missing saved skill meaning/state")
        for name in ("resume_evidence_strength", "skill_gap", "priority"):
            value = row.get(name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
                raise ValueError("Invalid saved score")
            if name != "priority" and value is not None and value > 1:
                raise ValueError("Saved score out of range")
        if row.get("resume_evidence_strength") is None and (row.get("skill_gap") is not None or row.get("priority") is not None):
            raise ValueError("An unscored saved skill cannot have a computed gap/priority")
        selected.append({key: deepcopy(row[key]) for key in _SKILL_FIELDS if key in row})
    for name in ("priority_order", "unscored_skill_ids"):
        values = report.get(name)
        if (not isinstance(values, list) or any(not isinstance(item, str) or item not in identifiers for item in values)
                or len(set(values)) != len(values)):
            raise ValueError("Invalid saved ranking")
    sources = report.get("source_index", {})
    if not isinstance(sources, dict) or any(not isinstance(key, str) or not isinstance(value, dict)
                                            for key, value in sources.items()):
        raise ValueError("Invalid saved evidence index")
    result = {key: deepcopy(report[key]) for key in _TOP_FIELDS if key in report}
    result.update(skills=selected, source_index=deepcopy(sources))
    return _public_data(result)


def _public_data(value):
    # Identity selection stays server-side. Artifacts are data, never tool permissions.
    private = {"user_id", "reviewed_resume", "credentials", "access_token", "refresh_token",
               "database_url", "file_path", "filesystem_path"}
    if isinstance(value, dict):
        return {key: _public_data(item) for key, item in value.items() if key.lower() not in private}
    if isinstance(value, list):
        return [_public_data(item) for item in value]
    return value


def selected_run(session: Session, user_id: UUID, family: JobFamily, report_id: str):
    """Capture the page-selected run and its current résumé in the caller's read transaction."""
    if not isinstance(report_id, str) or not _RUN_ID.fullmatch(report_id):
        raise HTTPException(422, "The saved report identifier is invalid.")
    run = SkillGapRunRecord
    query = (
        select(run.resume_id, run.resume_hash, run.reviewed_resume_snapshot, run.report, run.status,
               run.created_at, run.completed_at, run.calculation_fingerprint,
               Resume.id.label("current_resume_id"), Resume.confirmed_data)
        .select_from(run)
        .join(Destination, and_(Destination.user_id == run.user_id, Destination.job_family == run.job_family))
        .join(Resume, and_(Resume.id == Destination.resume_id, Resume.user_id == Destination.user_id))
        .where(run.id == UUID(hex=report_id), run.user_id == user_id, run.job_family == family)
    )
    return session.execute(query).one_or_none()


def verified_report(row, user_id: UUID, family: JobFamily, *, snapshot: ResumeSnapshot | None = None) -> dict | None:
    """Return a verified report, or None for an owned selected run that did not complete."""
    if row is None:
        raise HTTPException(404, "The selected skill-gap report is unavailable for this career direction.")
    if (row.resume_id != row.current_resume_id
            or canonical_hash(confirmed_resume_data(row.confirmed_data)) != row.resume_hash
            or (snapshot is not None and (row.resume_id != snapshot.id or row.resume_hash != snapshot.resume_hash))):
        raise HTTPException(409, "The selected skill-gap report is for a different resume version.")
    if row.status in ("queued", "running", "failed"):
        return None
    if (row.status != "completed" or row.completed_at is None or row.completed_at < row.created_at
            or not row.calculation_fingerprint or canonical_hash(row.reviewed_resume_snapshot) != row.resume_hash):
        raise ValueError("Invalid saved report metadata")
    report = row.report
    if (not isinstance(report, dict) or report.get("user_id") != str(user_id)
            or report.get("resume_id") != str(row.resume_id) or report.get("job_family") != family
            or report.get("database_used") is not True):
        raise ValueError("Saved report ownership does not match")
    return report


class ReadOnlyReportSource(ReadOnlyDatabaseSource):
    def get_report(self, snapshot: ResumeSnapshot, *, report_id: str | None = None) -> dict:
        # Gaps selects the run for the current workflow. Looking up a different "latest"
        # run here could surface a historical report when the page has none.
        if report_id is None:
            raise HTTPException(404, "No skill-gap report is currently selected. Wait for Gaps to load and try again.")
        try:
            with self._session() as session:
                row = selected_run(session, snapshot.user_id, snapshot.job_family, report_id)
            report = verified_report(row, snapshot.user_id, snapshot.job_family, snapshot=snapshot)
            if report is None:
                raise HTTPException(409, f"The selected skill-gap analysis is {row.status}. No completed report was read.")
            projected = _project_report(report)
            result = {
                "run_id": report_id, "resume_id": str(snapshot.id), "job_family": snapshot.job_family,
                "created_at": row.created_at.isoformat(), "completed_at": row.completed_at.isoformat(),
                "calculation_fingerprint": row.calculation_fingerprint,
                "freshness": "Saved report for the current resume; current algorithm and cloud versions were not revalidated.",
                "match": summarize_match(projected),
                "report": projected,
            }
            if len(json.dumps(result, ensure_ascii=False, allow_nan=False)) > MAX_REPORT_CHARACTERS:
                raise ValueError("Saved report is too large for this conversation")
            return result
        except (SQLAlchemyError, CopilotReadOnlyError, ValueError, TypeError, AttributeError,
                KeyError, RecursionError, ArithmeticError):
            raise HTTPException(503, "The saved skill-gap report could not be read. Please try again.") from None
