"""Read the selected destination's saved Action plan in the order used by frontend/lib/career.ts."""
from math import inf
from typing import get_args
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.exc import SQLAlchemyError

from app.models import Destination, Resume, User
from app.schemas.skill_gap_web import JobFamily
from app.services import plans
from app.services.certifications.ranking import STRONG_STRENGTH
from app.services.copilot.readonly import CopilotReadOnlyError, ReadOnlyDatabaseSource
from app.services.copilot.reports import selected_run, verified_report
from app.services.resources import resources_for

_TYPE_ORDER = {"project": 0, "online_course": 1, "school_course": 2, "certification": 3, "student_org": 4}


def _gap_ranks(report: dict) -> dict[str, int]:
    # rankGaps uses all scored, in-demand skills below strong evidence, with demand share breaking ties.
    gaps = []
    for skill in report["skills"]:
        strength = skill["resume_evidence_strength"]
        if (strength is None or strength >= STRONG_STRENGTH or skill["skill_gap"] is None
                or skill.get("skill_gap_grade") is None):
            continue
        demand = skill["demand"]
        count = demand["required_job_count"] + demand["preferred_only_job_count"]
        if demand["N"] > 0 and count > 0:
            gaps.append((-(skill["priority"] or 0), -count / demand["N"], skill["skill_id"]))
    return {skill_id: index for index, (_, _, skill_id) in enumerate(sorted(gaps))}


def _timestamp_key(timestamp: str) -> str:
    # In ISO strings, the page's localeCompare sorts a fractional dot before a positive offset sign.
    return timestamp.replace("+", "/")


def _ordered_plan(family: JobFamily, items: list[dict], resources: dict[str, dict], ranks: dict[str, int]) -> dict:
    done = []
    main = []
    alongside = []
    for item in items:
        resource = resources[item["resource_id"]]
        skill = min(resource["skills"], key=lambda skill: ranks.get(skill, inf), default=None)
        step = {**item, "title": resource["title"], "type": resource["type"],
                "description": resource.get("description", ""), "skill_id": skill,
                "gap_rank": ranks[skill] + 1 if skill in ranks else None}
        if item["status"] == "done":
            done.append(step)
        elif resource.get("alongside"):
            alongside.append(step)
        else:
            main.append(step)

    def open_order(step):
        position = step["position"]
        return (position if position is not None else inf, ranks.get(step["skill_id"], inf),
                _TYPE_ORDER[step["type"]], _timestamp_key(step["saved_at"]))

    done.sort(key=lambda step: _timestamp_key(step["done_at"] or ""))
    main.sort(key=open_order)
    alongside.sort(key=open_order)
    return {"job_family": family, "total": len(items), "completed_count": len(done),
            "next_step": main[0] if main else None, "done": done, "ahead": main, "alongside": alongside}


class ReadOnlyActionPlanSource(ReadOnlyDatabaseSource):
    def get_plan(self, user_id: UUID, job_family: JobFamily, *, report_id: str | None = None) -> dict:
        if job_family not in get_args(JobFamily):
            raise HTTPException(422, "Select a career direction to read your saved Action plan.")
        # Like the plan page, a direction must have a résumé belonging to this user before its plan can load.
        school_query = (
            select(User.university).select_from(Destination)
            .join(User, User.id == Destination.user_id)
            .join(Resume, and_(Resume.id == Destination.resume_id, Resume.user_id == Destination.user_id))
            .where(Destination.user_id == user_id, Destination.job_family == job_family)
        )
        try:
            with self._session(repeatable=True) as session:
                destination = session.execute(school_query).one_or_none()
                if destination is None:
                    raise HTTPException(404, "No confirmed résumé is saved for this career direction.")
                items = plans.items(session, user_id, job_family)
                if not items:
                    return _ordered_plan(job_family, [], {}, {})
                run = selected_run(session, user_id, job_family, report_id) if report_id is not None else None

            # Fetch the public catalog only after releasing the private connection. A cold catalog
            # cache may need a database connection of its own. Apply the same visibility as GET /plan.
            resources = {resource["id"]: resource for resource in resources_for(job_family, destination.university)}
            visible = [item for item in items if item["resource_id"] in resources]
            report = verified_report(run, user_id, job_family) if visible and report_id is not None else None
            return _ordered_plan(job_family, visible, resources, _gap_ranks(report) if report is not None else {})
        except (SQLAlchemyError, CopilotReadOnlyError, ValueError, OSError, TypeError, KeyError, AttributeError,
                RecursionError, ArithmeticError):
            raise HTTPException(503, "Your saved Action plan could not be read. Please try again.") from None
