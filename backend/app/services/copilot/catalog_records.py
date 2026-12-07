"""Public resource records for Copilot, read from the same catalogs as Resources."""
import re

from yaml import YAMLError

from app.schemas.resources import Resource
from app.services import catalog_store, resources, uw_courses
from app.services.copilot.school_courses import course_guide_index, school_course_record

_DATABASE_KINDS = {"certification", "school_course", "student_org"}


def _with_roles(record: dict, families) -> dict:
    # Resources associates a record with a role when they share a mapped skill.
    by_role = {}
    for family in families:
        available = resources.family_skills(family)
        skills = [skill for skill in record["skills"] if skill in available]
        if skills:
            by_role[family] = skills
    record.update(roles=list(by_role), skills_by_role=by_role)
    return record


def _resource(entry: dict) -> dict:
    # Pydantic projects only public Resource fields; keep the catalog's wording and units.
    record = Resource.model_validate(entry).model_dump(exclude_unset=True, exclude_none=True)
    duration = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:h|hrs?|hours?)", record.get("time", ""), re.I)
    if duration:
        record["estimated_hours"] = float(duration[1])
    return _with_roles(record, resources.FAMILY_TO_CATALOG)


def _project_record(project: dict) -> dict:
    record = resources._project(project)
    for key in ("estimated_hours", "skills_practiced", "prerequisites", "deliverables", "source", "source_repo"):
        if key in project:
            record[key] = project[key]
    families = [family for family, path in resources.FAMILY_TO_CATALOG.items() if path == project["career_path"]]
    return _with_roles({k: v for k, v in record.items() if v is not None}, families)


def _certification_record(item) -> dict:
    by_role = item.skills
    return {"id": item.id, "type": "certification", "title": item.name, "provider": item.provider,
            "url": item.url, "level": item.level, "cost": resources.certification_cost(item),
            "cost_note": item.cost_note, "cost_usd": item.cost_usd, "last_verified": item.last_verified,
            "skills": sorted({skill for skills in by_role.values() for skill in skills}),
            "roles": list(by_role), "skills_by_role": by_role}


def load_records(kinds: set[str]) -> tuple[list[dict], dict[str, str]]:
    """Load just the source families requested. Database and fallback snapshots share a contract."""
    records = []
    provenance = {}
    try:
        db_kinds = kinds & _DATABASE_KINDS
        if db_kinds:
            snapshot = catalog_store.get_snapshot()
            source = "active database catalog" if snapshot.source == "database" else "catalog file fallback"
            provenance.update(dict.fromkeys(db_kinds, source))
            if "certification" in kinds:
                if snapshot.source == "files" and snapshot.certification_version == "empty":
                    raise catalog_store.CatalogUnavailable()
                records.extend(_certification_record(item) for item in snapshot.certifications)
            if "school_course" in kinds:
                courses = snapshot.school_courses
                has_uw = any(resources.same_school(entry["school"], uw_courses.SCHOOL) for entry in courses)
                guides = course_guide_index() if has_uw else {}
                for entry in courses:
                    course = school_course_record(entry, guides)
                    records.append(_with_roles(course, resources.FAMILY_TO_CATALOG))
            if "student_org" in kinds:
                for entry in snapshot.student_orgs:
                    records.append(_resource({**entry, **resources.school_details(entry)}))
        if "online_course" in kinds:
            provenance["online_course"] = "CareerGPS online course catalog file"
            records.extend(_resource(entry) for entry in resources.load_catalog()
                           if entry["type"] == "online_course" and not entry.get("school"))
        if "project" in kinds:
            provenance["project"] = "CareerGPS project catalog files"
            records.extend(_project_record(entry) for entry in resources.load_projects())
    except (OSError, ValueError, KeyError, TypeError, YAMLError):
        raise catalog_store.CatalogUnavailable() from None
    return records, provenance
