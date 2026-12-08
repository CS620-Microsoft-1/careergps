"""Public details from saved posting analyses, in the order recorded by the analysis."""
from decimal import Decimal
import re
from uuid import UUID

from sqlalchemy import JSON, func, select, type_coerce
from sqlalchemy.orm import Session

from app.models import (
    JobAnalysisCompensation, JobAnalysisCondition, JobAnalysisLocation, JobAnalysisQualification,
    JobAnalysisResponsibility, JobPosting,
)

# The number is per posting and per section, so a long posting can't crowd out its comparison.
_ITEM_LIMIT = 6
_TEXT_LIMIT = 320
_COLLECTIONS = (
    ("locations", JobAnalysisLocation, ()),
    ("responsibilities", JobAnalysisResponsibility, ()),
    ("qualifications", JobAnalysisQualification, ("level", "categories")),
    ("job_conditions", JobAnalysisCondition, ("type",)),
    ("compensation", JobAnalysisCompensation, ("type", "minimum", "maximum", "currency", "interval", "applies_to")),
)


def qualification_exists(term: str | None, level: str | None):
    """Match the requested text and level on one saved item, once per posting."""
    model = JobAnalysisQualification
    query = select(model.job_posting_id).where(model.job_posting_id == JobPosting.id)
    if term:
        # Literal whole terms distinguish SQL from NoSQL and preserve symbols in C++.
        phrase = r"\s+".join(re.escape(word.lower()) for word in term.split())
        query = query.where(func.lower(model.value).regexp_match(r"(^|[^\w+#])" + phrase + r"($|[^\w+#])"))
    if level:
        query = query.where(model.level == level)
    return query.correlate(JobPosting).exists()


def _field(model, name: str):
    column = getattr(model, name)
    if name == "categories":
        # SQLite represents the fixture's text array as JSON. PostgreSQL keeps its native ARRAY.
        return type_coerce(column, column.type.with_variant(JSON(), "sqlite")).label(name)
    if name in ("value", "applies_to"):
        return func.substr(column, 1, _TEXT_LIMIT + 1).label(name)
    return column


def load_analysis_details(session: Session, ids: list[UUID]) -> dict[UUID, dict]:
    """Read only the public structured fields for already selected saved analysis identifiers."""
    details = {job_id: {} for job_id in ids}
    if not details:
        return details
    for section, model, extras in _COLLECTIONS:
        for entry in details.values():
            entry[section] = []
        fields = ("value", *extras)
        ranked = select(
            model.job_posting_id, *(_field(model, field) for field in fields),
            func.row_number().over(partition_by=model.job_posting_id, order_by=model.position).label("item_number"),
            func.count().over(partition_by=model.job_posting_id).label("item_count"),
        ).where(model.job_posting_id.in_(ids)).subquery()
        page = (select(ranked).where(ranked.c.item_number <= _ITEM_LIMIT)
                .order_by(ranked.c.job_posting_id, ranked.c.item_number))
        for row in session.execute(page).mappings():
            record = {}
            for field in fields:
                value = row[field]
                if isinstance(value, str) and len(value) > _TEXT_LIMIT:
                    value = value[:_TEXT_LIMIT] + "…"
                    record.setdefault("excerpted_fields", []).append(field)
                if isinstance(value, Decimal):
                    value = format(value, "f")
                record[field] = value
            entry = details[row["job_posting_id"]]
            entry[section].append(record)
            if row["item_count"] > _ITEM_LIMIT:
                entry.setdefault("omitted_items", {})[section] = row["item_count"] - _ITEM_LIMIT
    return details
