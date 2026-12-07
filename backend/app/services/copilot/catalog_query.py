"""Bounded, read-only queries over the public CareerGPS resource catalog."""
from collections import Counter
import re
from typing import get_args

from app.schemas.copilot import PublicCatalogQuery
from app.schemas.resources import ResourceType
from app.services.copilot.catalog_names import lookup_key
from app.services.copilot.catalog_records import load_records
from app.services.copilot.school_courses import matches_course_code
from app.services.resources import same_school, school_key


def _contains_words(text: str, search: str) -> bool:
    """Match complete catalog words: SQL matches relational_sql and excludes NoSQL."""
    needle = lookup_key(search)
    return bool(needle) and f" {needle} " in f" {lookup_key(text)} "


def _cost_category(row: dict) -> str | None:
    label = lookup_key(row.get("cost") or "")
    if label == "free to audit":
        return "free_to_audit"
    price = row.get("cost_usd")
    if label == "free" or price == 0:
        return "free"
    if price is not None or re.search(r"\$\s*\d", row.get("cost") or "") or "subscription" in label.split():
        return "paid"
    return None


def _includes_credits(value: str, wanted: int) -> bool:
    # Only a stated value or closed interval supports this filter.
    match = re.fullmatch(r"\s*(\d+)\s*(?:(?:[-–—]|to)\s*(\d+))?\s*", value, re.IGNORECASE)
    if not match:
        return False
    return int(match[1]) <= wanted <= int(match[2] or match[1])


def _matches(row: dict, args: PublicCatalogQuery) -> bool:
    if args.school and not same_school(row.get("school"), args.school):
        return False
    if args.provider and lookup_key(row.get("provider") or "") != lookup_key(args.provider):
        return False
    if args.role and args.role not in row.get("roles", []):
        return False
    skills = row.get("skills", [])
    if args.role and "skills_by_role" in row:
        skills = row["skills_by_role"].get(args.role, [])
    if args.skill and not any(_contains_words(skill, args.skill) for skill in skills):
        return False
    if args.level and lookup_key(row.get("level") or "") != lookup_key(args.level):
        return False
    if args.cost and _cost_category(row) != args.cost:
        return False
    if args.max_hours is not None:
        hours = row.get("estimated_hours")
        if hours is None or hours > args.max_hours:
            return False
    if args.credits is not None and not _includes_credits(row.get("credits") or "", args.credits):
        return False
    if args.query:
        text = " ".join([row["id"], row["title"], row.get("provider") or "", row.get("course_code") or "",
                         row.get("description") or "", *skills])
        terms = lookup_key(args.query).split()
        if not (terms and set(terms) <= set(lookup_key(text).split())):
            return row["type"] == "school_course" and matches_course_code(args.query, row)
    return True


def _named(row: dict, query: str) -> bool:
    key = lookup_key(query)
    labels = [row["id"], row["title"], f"{row.get('provider') or ''} {row['title']}"]
    if row["type"] == "school_course":
        if matches_course_code(query, row):
            return True
        _, colon, name = row["title"].partition(":")
        if colon:
            labels.append(name)
    return bool(key) and any(key == lookup_key(label) for label in labels)


def _compare(rows: list[dict], items: list[str]) -> tuple[int, list[dict]]:
    identities = set()
    comparisons = []
    for item in items:
        by_id = [row for row in rows if row["id"] == item]
        matches = by_id or [row for row in rows if _named(row, item)]
        identities.update((row["type"], row["id"]) for row in matches)
        if not matches:
            comparisons.append({"query": item, "status": "not_found"})
        elif len(matches) == 1:
            comparisons.append({"query": item, "status": "matched", "record": matches[0]})
        else:
            fields = ("type", "id", "title", "provider", "school", "course_code")
            candidates = [{key: row[key] for key in fields if row.get(key)} for row in matches[:5]]
            comparisons.append({"query": item, "status": "ambiguous", "match_count": len(matches),
                                "candidates": candidates})
    return len(identities), comparisons


def _page(rows: list, offset: int, limit: int, field: str) -> dict:
    end = offset + limit
    return {field: rows[offset:end], "offset": offset, "next_offset": end if end < len(rows) else None}


def _group(rows: list[dict], field: str) -> list[dict]:
    # Combine spellings of the same label and keep a readable catalog spelling for evidence.
    counts = Counter(row.get(field) or None for row in rows)
    key_for = school_key if field == "school" else lookup_key
    totals = Counter()
    labels = {}
    for label, count in sorted(counts.items(), key=lambda pair: (-len(pair[0] or ""), pair[0] or "")):
        key = key_for(label) if label else None
        labels.setdefault(key, label)
        totals[key] += count
    ordered = sorted(totals.items(), key=lambda item: (-item[1], item[0] or ""))
    return [{"value": labels[key], "count": count} for key, count in ordered]


def query_catalog(args: PublicCatalogQuery) -> dict:
    kinds = set(args.types or get_args(ResourceType))
    records, provenance = load_records(kinds)
    unique = {(row["type"], row["id"]): row for row in records if row["type"] in kinds}
    rows = [row for row in unique.values() if _matches(row, args)]
    filters = args.model_dump(include={"types", "school", "provider", "skill", "role", "level", "cost",
                                       "credits", "max_hours", "query"}, exclude_none=True)
    filters["types"] = sorted(kinds)
    result = {"operation": args.operation, "scope": "CareerGPS public catalog", "filters": filters,
              "provenance": provenance, "total": len(rows)}
    if args.operation == "count":
        return result
    if args.operation == "group":
        groups = _group(rows, args.group_by)
        result.update(group_by=args.group_by, group_count=len(groups))
        result.update(_page(groups, args.offset, args.limit, "groups"))
        return result
    rows.sort(key=lambda row: (lookup_key(row["title"]), row["type"], row["id"]))
    if args.operation == "compare":
        result["total"], result["comparisons"] = _compare(rows, args.items)
    else:
        result.update(_page(rows, args.offset, args.limit, "records"))
    return result
