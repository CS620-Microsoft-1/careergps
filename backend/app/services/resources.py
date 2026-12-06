"""The curated resource catalog, filtered by role and school.

Certifications, school courses and student orgs come from the database (app/services/catalog_store.py);
online courses from data/resources.yaml and projects from data/projects.json. The database is seeded
from data/resources.yaml plus the UW–Madison course guide data in data/uw_courses.
"""
from functools import lru_cache
import json
import unicodedata

import yaml

from app.core.config import BACKEND_ROOT
from app.services import catalog_store, uw_courses
from app.services.course_listing import is_listed
from app.services.skill_gaps.assets import ASSET_ROOT
from app.services.skill_gaps.storage import load

CATALOG_PATH = BACKEND_ROOT / "data" / "resources.yaml"
PROJECTS_PATH = BACKEND_ROOT / "data" / "projects.json"
# Real projects pulled from GitHub by scripts/sync_github_projects.py (optional; may be absent).
GITHUB_PROJECTS_PATH = BACKEND_ROOT / "data" / "github_projects.json"

# projects.json names roles by career path.
FAMILY_TO_CATALOG = {
    "software_engineer": "Software Engineering",
    "data_analyst": "Data Analyst",
    "ai_engineer": "AI/ML Engineering",
}

# Spellings students use for the same school, after school_key.
_SCHOOL_ALIASES = {"uwmadison": "universityofwisconsinmadison"}


def school_key(name: str | None) -> str:
    """Shared school identifier for public filtering and grouping, including known aliases."""
    key = "".join(char for char in unicodedata.normalize("NFKC", name or "").casefold() if char.isalnum())
    return _SCHOOL_ALIASES.get(key, key)


def same_school(school: str | None, university: str | None) -> bool:
    """Whether a catalog row's school is the student's university, whichever way it is spelled."""
    key = school_key(school)
    return bool(key) and key == school_key(university)


@lru_cache
def load_catalog() -> tuple[dict, ...]:
    entries = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))["resources"] + uw_courses.course_entries()
    ids = [entry["id"] for entry in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate resource id in data/resources.yaml or data/uw_courses")
    return tuple(entries)


@lru_cache
def load_projects() -> tuple[dict, ...]:
    """Hand-written projects first, then the GitHub-sourced ones; an id appears once."""
    projects = json.loads(PROJECTS_PATH.read_text(encoding="utf-8"))
    if GITHUB_PROJECTS_PATH.exists():
        projects += json.loads(GITHUB_PROJECTS_PATH.read_text(encoding="utf-8"))
    unique: dict[str, dict] = {}
    for project in projects:
        unique.setdefault(project["id"], project)
    return tuple(unique.values())


def _project(project: dict) -> dict:
    """A projects.json entry (the resources agent's catalog) as a resource."""
    # Projects have no provider to name; the card's spot for it stays empty.
    return {"id": project["id"], "type": "project", "title": project["title"], "provider": "",
            "meta": f"{project['difficulty'].capitalize()} · about {project['estimated_hours']} hours",
            "time": f"{project['estimated_hours']} h", "level": project["difficulty"].capitalize(),
            "description": project["description"], "skills": project["supported_skill_ids"],
            "url": project.get("url")}


def certification_cost(item) -> str:
    """Short cost for a card: "Free", "$150 exam", "$59/mo with Coursera Plus"."""
    if item.cost_usd is None:
        return item.cost_note
    if item.cost_usd == 0:
        return "Free"
    price = f"${item.cost_usd:g}"
    note = item.cost_note.lower()
    if "coursera plus" in note:
        return f"{price}/mo with Coursera Plus"
    if "voucher" in note:
        return f"{price} voucher"
    return f"{price} exam" if "exam" in note else price


def school_details(entry: dict) -> dict:
    """time / cost for database rows, which store only meta text (a migration could add columns).

    A course's time is its credits. A club's meta reads "When · cost" ("Weekly coding meetups · free");
    any other shape becomes its time as written, so nothing is lost.
    """
    if entry["type"] == "school_course":
        credits = entry.get("credits")
        return {"time": f"{credits} credit" + ("" if credits == "1" else "s")} if credits else {}
    when, _, cost = entry["meta"].rpartition(" · ")
    if when and (cost.lower().startswith("free") or cost.startswith("$")):
        return {"time": when, "cost": cost[0].upper() + cost[1:]}
    return {"time": entry["meta"]} if entry["meta"] else {}


def _certification(item, family: str) -> dict:
    """A certifications.json entry as a resource; its skills are listed per role."""
    if item.cost_usd is None:
        cost = item.cost_note  # Subscription or unpublished price: the note is all there is.
    elif item.cost_usd == 0:
        cost = "Free"
    else:
        cost = f"${item.cost_usd:g} · {item.cost_note}"
    return {"id": item.id, "type": "certification", "title": item.name, "provider": item.provider,
            "meta": f"{item.level.capitalize()} · {cost}", "cost": certification_cost(item),
            "level": item.level.capitalize(), "description": "", "skills": item.skills[family],
            "url": item.url}


@lru_cache
def family_skills(family: str) -> frozenset[str]:
    catalog = load(ASSET_ROOT / "core_catalog.json")
    return frozenset(skill["skill_id"] for module in catalog["families"][family]["modules"]
                     for skill in module["skills"])


def resources_for(family: str, university: str | None) -> list[dict]:
    """Resources that close at least one of the role's skills; school ones only for that school.
    School courses not taught recently are left out (course_listing.is_listed)."""
    skills = family_skills(family)
    school = school_key(university)
    result = []
    snapshot = catalog_store.get_snapshot()
    online = [entry for entry in load_catalog() if entry["type"] not in catalog_store.DATABASE_TYPES]
    certifications = [_certification(item, family) for item in snapshot.certifications if family in item.skills]
    projects = [_project(project) for project in load_projects() if project["career_path"] == FAMILY_TO_CATALOG[family]]
    # Same order as before the move: clubs, online courses, school courses, certifications, projects.
    for entry in [*snapshot.student_orgs, *online, *snapshot.school_courses, *certifications, *projects]:
        if entry.get("school") and school_key(entry["school"]) != school:
            continue
        if entry["type"] == "school_course" and not is_listed(entry):
            continue
        closes = [skill for skill in entry["skills"] if skill in skills]
        if closes:
            extra = school_details(entry) if entry["type"] in catalog_store.DATABASE_TYPES else {}
            result.append({**entry, **extra, "skills": closes})
    return result
