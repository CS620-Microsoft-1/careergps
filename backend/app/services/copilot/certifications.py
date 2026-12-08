"""Look up a named credential in the active catalog used by Resources."""
from fastapi import HTTPException
from yaml import YAMLError

from app.services import catalog_store
from app.services.copilot.catalog_names import lookup_key

_PUBLIC_FIELDS = {"id", "name", "provider", "url", "cost_usd", "cost_note", "level", "skills", "last_verified"}


def lookup_certification(query: str) -> dict | None:
    query = query.strip()
    key = lookup_key(query)
    if not key:
        return None
    try:
        snapshot = catalog_store.get_snapshot()
    except (OSError, ValueError, KeyError, TypeError, YAMLError):
        raise catalog_store.CatalogUnavailable() from None
    if snapshot.source == "files" and snapshot.certification_version == "empty":
        raise catalog_store.CatalogUnavailable()

    matches = []
    for item in snapshot.certifications:
        if item.id == query:
            return item.model_dump(include=_PUBLIC_FIELDS)
        if key in (lookup_key(item.name), lookup_key(item.id)):
            matches.append(item)
    if len(matches) > 1:
        raise HTTPException(409, "This name matches several certifications. Ask for the exact catalog ID.")
    return matches[0].model_dump(include=_PUBLIC_FIELDS) if matches else None
