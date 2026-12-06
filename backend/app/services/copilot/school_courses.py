"""Verify campus course codes and credits against the active public catalog."""
import re

from fastapi import HTTPException
from yaml import YAMLError

from app.schemas.resources import Resource
from app.services import catalog_store, uw_courses
from app.services.resources import same_school
from app.services.student_courses import canonical_subject_code

_PUBLIC_FIELDS = {"id", "type", "school", "course_code", "title", "provider", "description",
                  "credits", "last_taught", "skills", "url"}


def _code_parts(code: str) -> tuple[set[str], str] | None:
    # The stored subject can be cross-listed, e.g. "COMP SCI/E C E 552".
    match = re.fullmatch(r"(.+?)[\s-]*(\d+[A-Z]?)", code.strip(), re.IGNORECASE)
    if not match:
        return None
    subjects = {canonical_subject_code(subject) for subject in match[1].split("/")}
    if "" in subjects or not any(char.isalpha() for char in match[1]):
        return None
    return subjects, match[2].upper()


def _is_listing(requested: tuple[set[str], str], catalog_code: str) -> bool:
    listed = _code_parts(catalog_code)
    return listed is not None and requested[1] == listed[1] and requested[0] <= listed[0]


def course_guide_index() -> dict[str, list[dict]]:
    """Index the optional guide once per query. Active catalog rows define membership."""
    index: dict[str, list[dict]] = {}
    try:
        for course in uw_courses.course_entries():
            index.setdefault(course["id"], []).append(course)
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return index


def _stored_code(entry: dict) -> str | None:
    if entry.get("course_code"):
        return entry["course_code"]
    # Hand-curated rows such as "STAT 240: Data Science Modeling I".
    head, colon, _ = entry["title"].partition(":")
    return head.strip() if colon and _code_parts(head) else None


def school_course_record(entry: dict, guide_index: dict[str, list[dict]]) -> dict:
    record = Resource.model_validate(entry).model_dump(include=_PUBLIC_FIELDS, exclude_none=True)
    if not (record.get("credits") or "").strip():
        record.pop("credits", None)
    code = _stored_code(entry)
    if not code:
        return record
    record["course_code"] = code
    record["course_codes"] = [code]
    stored = _code_parts(code)
    if not stored or not same_school(entry["school"], uw_courses.SCHOOL):
        return record
    guides = [guide for guide in guide_index.get(entry["id"], [])
              if same_school(guide["school"], entry["school"]) and _is_listing(stored, guide["course_code"])]
    if len(guides) == 1:
        guide = guides[0]
        if guide["course_code"] != code:
            record["course_codes"].append(guide["course_code"])
        if "credits" not in record and isinstance(guide.get("credits"), str) and guide["credits"].strip():
            record["credits"] = guide["credits"]
            record["credits_source"] = {"label": "UW–Madison course guide (saved snapshot)", "url": guide["url"]}
    return record


def matches_course_code(query: str, record: dict) -> bool:
    parts = _code_parts(query)
    codes = record.get("course_codes") or [record.get("course_code")]
    return any(code and (query.strip().casefold() == code.casefold() or
                         (parts is not None and _is_listing(parts, code))) for code in codes)


def lookup_school_course(school: str, course_code: str) -> dict | None:
    if not course_code.strip() or not school.strip():
        return None
    try:
        entries = catalog_store.get_snapshot().school_courses
        guides = course_guide_index() if same_school(school, uw_courses.SCHOOL) else {}
        records = (school_course_record(entry, guides) for entry in entries if same_school(entry["school"], school))
        matches = [record for record in records if matches_course_code(course_code, record)]
    except (OSError, ValueError, KeyError, TypeError, YAMLError):
        raise catalog_store.CatalogUnavailable() from None
    if len(matches) > 1:
        raise HTTPException(409, "Several catalog records match this school and course code. The course details and credits cannot be verified uniquely.")
    return matches[0] if matches else None
