"""Read individual online courses from the same catalog as the Resources page."""
from fastapi import HTTPException
from yaml import YAMLError

from app.schemas.resources import Resource
from app.services import resources
from app.services.catalog_store import CatalogUnavailable
from app.services.copilot.catalog_names import lookup_key

_PUBLIC_FIELDS = {"id", "type", "title", "provider", "meta", "time", "cost", "level", "description", "skills", "url"}


def lookup_online_course(query: str) -> dict | None:
    key = lookup_key(query)
    if not key:
        return None
    matches = []
    try:
        for entry in resources.load_catalog():
            if entry["type"] != "online_course" or entry.get("school"):
                continue
            if key in (lookup_key(entry["title"]), lookup_key(f"{entry['provider']} {entry['title']}")):
                matches.append(Resource.model_validate(entry))
    except (OSError, KeyError, ValueError, TypeError, YAMLError):
        raise CatalogUnavailable() from None
    if len(matches) > 1:
        options = ", ".join(f"{course.provider} — {course.title}" for course in matches[:5])
        raise HTTPException(409, f"Several online courses match. Ask which provider and course the user means: {options}.")
    return matches[0].model_dump(include=_PUBLIC_FIELDS, exclude_unset=True, exclude_none=True) if matches else None
