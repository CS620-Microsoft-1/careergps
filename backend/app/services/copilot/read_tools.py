"""Read-only personal and catalog tools exposed to the single Copilot Agent."""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.copilot import (
    CatalogReadArguments, CopilotSource, PublicCatalogQuery, ReportReadArguments, ResumeReadArguments,
    SchoolCourseReadArguments,
)
from app.schemas.skill_gap_web import JobFamily
from app.services.copilot.catalog_query import query_catalog
from app.services.copilot.certifications import lookup_certification
from app.services.copilot.online_courses import lookup_online_course
from app.services.copilot.readonly import ReadOnlyResumeSource
from app.services.copilot.reports import ReadOnlyReportSource
from app.services.copilot.school_courses import lookup_school_course

MAX_TOOL_CHARACTERS = 80_000
PUBLIC_CATALOG_TOOLS = {"get_certification", "get_online_course", "get_school_course", "query_public_catalog"}


class ToolContractError(ValueError):
    pass


def tool_definitions(export_schema) -> list[dict]:
    return [
        {"type": "function", "name": "get_confirmed_resume", "strict": True,
         "description": "Use only when an answer needs facts from the caller's confirmed resume. "
                        "Request the needed sections for the selected career direction.",
         "parameters": export_schema(ResumeReadArguments)},
        {"type": "function", "name": "get_skill_gap_report", "strict": True,
         "description": "Read the selected existing report for the caller's direction and confirmed resume "
                        "for its overall match.score, skill scores, evidence and priorities. Read it to "
                        "explain a specific displayed match. Use the product guide directly for general "
                        "questions about the formula or how to find or export a report.",
         "parameters": export_schema(ReportReadArguments)},
        {"type": "function", "name": "get_certification", "strict": True,
         "description": "Look up a certification by its name or catalog ID in the active CareerGPS catalog. "
                        "A target role is optional. Answer directly with the returned catalog fields "
                        "and cite its source ID only after a successful lookup.",
         "parameters": export_schema(CatalogReadArguments)},
        {"type": "function", "name": "get_online_course", "strict": True,
         "description": "Look up a named online course in CareerGPS by its title or its provider and title. "
                        "Use for questions about the course itself, even before the user selects a role.",
         "parameters": export_schema(CatalogReadArguments)},
        {"type": "function", "name": "get_school_course", "strict": True,
         "description": "Verify a university course in CareerGPS using its school and full course code. "
                        "Use this for its credits and description. If the record or its credits are missing, "
                        "say the requested information cannot be verified. Never estimate credits.",
         "parameters": export_schema(SchoolCourseReadArguments)},
        {"type": "function", "name": "query_public_catalog", "strict": True,
         "description": "List, filter, count, group or compare public CareerGPS resources. "
                        "For a university course count, use count, school_course and the school alone. "
                        "Look up named projects or student organizations using list with query. "
                        "Carry applicable filters forward for follow-ups. Use null or [] for unused filters.",
         "parameters": export_schema(PublicCatalogQuery)},
    ]


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate argument key")
        result[key] = value
    return result


def _constant(value):
    raise ValueError("Non-finite JSON argument")


def _excerpt(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= 4000 else text[:3950] + " … (excerpt)"


def _report_excerpt(data: dict) -> str:
    report = data["report"]
    match = data.get("match")
    lines = [f"Saved report: {data['run_id']}", f"Completed: {data['completed_at']}",
             f"Career direction: {data['job_family']}",
             f"Overall match score (0–1): {match['score'] if match is not None else 'unavailable'}",
             f"Policy: {report.get('policy_version', 'not recorded')}",
             str(data.get("freshness", "Saved report; current algorithm not revalidated.")),
             "Saved values: skill | evidence strength | gap | priority | calculation state"]
    for skill in report.get("skills", []):
        values = [skill.get("skill_name") or skill.get("skill_id") or "Skill",
                  *("not scored" if skill.get(key) is None else str(skill[key])
                    for key in ("resume_evidence_strength", "skill_gap", "priority")),
                  skill.get("calculation_state", "not recorded")]
        lines.append(" | ".join(str(value) for value in values))
    return "\n".join(lines)


class ReadOnlyTools:
    def __init__(self, user_id: UUID, job_family: JobFamily | None,
                 resumes: ReadOnlyResumeSource, reports: ReadOnlyReportSource,
                 *, report_id: str | None = None):
        self.user_id = user_id
        self.job_family = job_family
        self.resumes = resumes
        self.reports = reports
        self.report_id = report_id
        self.sources: dict[str, CopilotSource] = {}
        self._snapshot = None
        self._cache: dict[tuple[str, str], dict] = {}
        self.executions = 0
        self._characters = 0

    def _resume(self):
        if self.job_family is None:
            raise HTTPException(422, "Select a career direction to use a saved résumé or gap report.")
        if self._snapshot is None:
            self._snapshot = self.resumes.get_snapshot(self.user_id, self.job_family)
        return self._snapshot

    def _source(self, identifier: str, label: str, value) -> dict:
        source = CopilotSource(id=identifier, label=label[:200], excerpt=_excerpt(value))
        return source.model_dump()

    @staticmethod
    def validate_call(name: str, raw_arguments: str):
        try:
            if not isinstance(raw_arguments, str) or len(raw_arguments) > 8000:
                raise ValueError("Invalid argument size")
            arguments = json.loads(raw_arguments, object_pairs_hook=_object, parse_constant=_constant)
            model = {"get_confirmed_resume": ResumeReadArguments,
                     "get_skill_gap_report": ReportReadArguments,
                     "get_certification": CatalogReadArguments,
                     "get_online_course": CatalogReadArguments,
                     "get_school_course": SchoolCourseReadArguments,
                     "query_public_catalog": PublicCatalogQuery}.get(name)
            if model is None:
                raise ValueError("Unregistered tool")
            parsed = model.model_validate(arguments)
        except (TypeError, ValueError, ValidationError):
            raise ToolContractError("Copilot requested an invalid read operation.") from None
        return parsed

    def execute(self, name: str, raw_arguments: str) -> dict:
        parsed = self.validate_call(name, raw_arguments)
        key = (name, json.dumps(parsed.model_dump(), sort_keys=True))
        if key in self._cache:
            return deepcopy(self._cache[key])
        if self.executions >= 2:
            return {"status": "read_limit", "message": "The read limit for this turn has been reached. Answer using only results already obtained."}
        self.executions += 1
        try:
            if name == "get_confirmed_resume":
                snapshot = self._resume()
                sections = {section: deepcopy(snapshot.confirmed_data[section]) for section in parsed.sections}
                data = {"resume_id": str(snapshot.id), "filename": snapshot.filename,
                        "job_family": snapshot.job_family, "confirmed_at": snapshot.confirmed_at,
                        "sections": sections}
                sources = [self._source(f"resume:{snapshot.id}:{section}",
                    "Saved résumé · " + section.replace("_", " "),
                    {"confirmed_at": snapshot.confirmed_at, "content": value})
                    for section, value in sections.items()]
            elif name == "get_skill_gap_report":
                data = self.reports.get_report(self._resume(), report_id=self.report_id)
                # One report is one document, even if it describes many skills. Together with
                # the five possible resume sections, the entire turn offers at most six IDs.
                # The complete saved report still reaches the model unchanged in data.
                sources = [self._source(f"report:{data['run_id']}:summary", "Saved skill-gap report",
                                       _report_excerpt(data))]
            elif name == "query_public_catalog":
                data = query_catalog(parsed)
                digest = sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
                label = f"CareerGPS public catalog · {parsed.operation}"
                if parsed.school:
                    label += f" · {parsed.school}"
                sources = [self._source(f"catalog-query:{digest}", label, data)]
            else:
                if name == "get_school_course":
                    data = lookup_school_course(parsed.school, parsed.course_code)
                    if data is None:
                        raise HTTPException(404, "CareerGPS cannot verify this course or its credits "
                                                 "for the requested school and code.")
                    kind, title_key = "school course", "title"
                elif name == "get_online_course":
                    data = lookup_online_course(parsed.query)
                    kind, title_key = "online course", "title"
                else:
                    data = lookup_certification(parsed.query)
                    kind, title_key = "certification", "name"
                if data is None:
                    raise HTTPException(404, f"No matching {kind} was found in the CareerGPS catalog.")
                prefix = kind.replace(" ", "_")
                identifier = f"{prefix}:{data['id']}"
                if len(identifier) > 200:
                    identifier = f"{prefix}-sha256:" + sha256(data["id"].encode()).hexdigest()
                sources = [self._source(identifier, f"CareerGPS {kind} catalog · {data[title_key]}", data)]
            # The data is already present once; only send ID mappings to the model.
            # The backend keeps the excerpts for the final user-visible citations.
            result = {"status": "ok", "data": data,
                      "sources": [{"id": source["id"], "label": source["label"]} for source in sources]}
            if name == "get_school_course" and "credits" not in data:
                result["message"] = "This course is recorded, but its credits cannot be verified from the catalog."
            encoded = json.dumps(result, ensure_ascii=False, default=str)
            if len(encoded) > MAX_TOOL_CHARACTERS or self._characters + len(encoded) > 100_000:
                raise HTTPException(503, "The result is too large for this turn. Narrow the request or ask for fewer items.")
            self._characters += len(encoded)
            for source in sources:
                self.sources[source["id"]] = CopilotSource.model_validate(source)
        except HTTPException as error:
            status = "not_found" if name in PUBLIC_CATALOG_TOOLS and error.status_code == 404 else "unavailable"
            result = {"status": status, "status_code": error.status_code,
                      "message": error.detail if isinstance(error.detail, str) else "The saved data is unavailable."}
        self._cache[key] = deepcopy(result)
        return result

    def selected_sources(self, identifiers: list[str]) -> list[CopilotSource]:
        if (self.sources and not identifiers or len(set(identifiers)) != len(identifiers)
                or any(identifier not in self.sources for identifier in identifiers)):
            raise ToolContractError("Copilot returned an unverified source reference.")
        return [self.sources[identifier] for identifier in identifiers]
