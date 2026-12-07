"""Read public source postings and their existing analyses within one database snapshot."""
from datetime import UTC, datetime, time, timedelta
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.models.job_posting import JobPosting as Posting
from app.models.job_posting_analysis import JobPostingAnalysis as Analysis
from app.schemas.copilot_jobs import JobPostingQuery
from app.services.copilot.job_analysis_details import load_analysis_details, qualification_exists
from app.services.copilot.readonly import CopilotReadOnlyError, ReadOnlyDatabaseSource

_STATUS = case((Posting.closed_at.is_(None), "open"), else_="closed")
_DESCRIPTION_LIMIT = 8_000
_FRESHNESS = case(
    (Analysis.job_posting_id.is_(None), "missing"),
    (or_(Analysis.source_content_hash.is_(None), Analysis.source_content_hash == "",
         Posting.content_hash == ""), "unknown"),
    (Analysis.source_content_hash == Posting.content_hash, "current"),
    else_="stale",
)
_SUMMARY = (Posting.id, Posting.title, Posting.company_name.label("company"), Posting.url, Posting.source,
            Posting.location, Posting.country, Posting.workplace_type, Posting.employment_type,
            _STATUS.label("status"), Posting.published_at, Posting.first_seen_at, Posting.last_seen_at,
            Posting.closed_at, Posting.salary_min, Posting.salary_max, Posting.salary_currency, Posting.salary_interval,
            _FRESHNESS.label("analysis_status"), Analysis.job_family.label("role"), Analysis.seniority,
            Analysis.analyzed_at)
_GROUP_FIELDS = {"company": Posting.company_name, "location": Posting.location, "country": Posting.country,
                 "workplace_type": Posting.workplace_type, "employment_type": Posting.employment_type,
                 "status": _STATUS, "role": Analysis.job_family, "seniority": Analysis.seniority,
                 "analysis_status": _FRESHNESS}


def _select(*fields):
    # Exactly one parent analysis per posting. Filtering on child facts uses EXISTS, never a fan-out join.
    return select(*fields).select_from(Posting).outerjoin(Analysis, Analysis.job_posting_id == Posting.id)


def _item_filter(item: str):
    try:
        return Posting.id == UUID(item)
    except ValueError:
        pass
    if item.startswith(("https://", "http://")):
        return Posting.url == item
    name = item.lower()
    exact_title = func.lower(Posting.title) == name
    company, separator, title = item.partition("|")
    if separator and company.strip() and title.strip():
        return or_(exact_title, and_(func.lower(Posting.company_name) == company.strip().lower(),
                                     func.lower(Posting.title) == title.strip().lower()))
    return or_(exact_title, func.lower(Posting.company_name + " " + Posting.title) == name)


def _source_filters(args: JobPostingQuery, as_of: datetime):
    conditions = []
    if args.company:
        company = args.company.lower()
        conditions.append(or_(func.lower(Posting.company_name) == company, func.lower(Posting.company_slug) == company))
    for field, value in ((Posting.title, args.title), (Posting.location, args.location)):
        if value:
            conditions.append(field.icontains(value, autoescape=True))
    if args.country:
        conditions.append(func.upper(Posting.country) == args.country.upper())
    for field, value in ((Posting.workplace_type, args.workplace_type), (Posting.employment_type, args.employment_type),
                         (_STATUS, args.status)):
        if value:
            conditions.append(field == value)
    if args.days is not None:
        conditions.append(Posting.first_seen_at.between(as_of - timedelta(days=args.days), as_of))
    if args.first_seen_from:
        conditions.append(Posting.first_seen_at >= datetime.combine(args.first_seen_from, time.min, tzinfo=UTC))
    if args.first_seen_to:
        conditions.append(Posting.first_seen_at <= datetime.combine(args.first_seen_to, time.max, tzinfo=UTC))
    return conditions


def _analysis_filters(args: JobPostingQuery):
    conditions = []
    for field, value in ((Analysis.job_family, args.role), (Analysis.seniority, args.seniority)):
        if value:
            conditions.append(field == value)
    if args.qualification or args.qualification_level:
        conditions.append(qualification_exists(args.qualification, args.qualification_level))
    if args.analysis_status == "available":
        conditions.append(Analysis.job_posting_id.is_not(None))
    elif args.analysis_status:
        conditions.append(_FRESHNESS == args.analysis_status)
    return conditions


def _coverage(session, conditions):
    statement = _select(_FRESHNESS.label("freshness"), func.count()).where(*conditions).group_by("freshness")
    counts = dict.fromkeys(("current", "stale", "unknown", "missing"), 0)
    counts.update(dict(session.execute(statement).all()))
    total = sum(counts.values())
    return {"postings": total, "with_saved_analysis": total - counts["missing"], **counts}


def _record(row):
    values = dict(row)
    values["id"] = str(values["id"])
    for field in ("first_seen_at", "last_seen_at", "closed_at", "published_at", "analyzed_at"):
        value = values[field]
        if value is not None:
            values[field] = (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(UTC).isoformat()
    return values


def _groups(session, args, conditions):
    # Group case-insensitively while retaining a source label and the null/blank bucket.
    value = func.nullif(func.trim(_GROUP_FIELDS[args.group_by]), "")
    statement = _select(func.min(value).label("value"), func.count().label("count")).where(*conditions)
    grouped = statement.group_by(func.lower(value)).subquery()
    group_count = session.scalar(select(func.count()).select_from(grouped))
    query = select(grouped).order_by(grouped.c.count.desc(), grouped.c.value.asc().nulls_last())
    page = session.execute(query.limit(args.limit).offset(args.offset)).mappings()
    return {"group_by": args.group_by, "group_count": group_count, "groups": [dict(row) for row in page],
            "offset": args.offset, "next_offset": args.offset + args.limit if args.offset + args.limit < group_count else None}


def _items(session, terms, conditions):
    items = []
    summaries = {}
    match_count = func.count().over()
    # Ingestion stores plain text. Only resolve the posting body for an unambiguous selector.
    description = case((match_count == 1, func.substr(Posting.description_text, 1, _DESCRIPTION_LIMIT + 1)))
    detail_cols = (description.label("description_excerpt"),
                   func.substr(Analysis.role_overview, 1, 801).label("overview"),
                   func.substr(Analysis.benefits, 1, 801).label("benefits"))
    for term in terms:
        query = _select(*_SUMMARY, *detail_cols, match_count.label("match_count")).where(
            *conditions, _item_filter(term)).order_by(Posting.first_seen_at.desc(), Posting.id)
        rows = session.execute(query.limit(5)).mappings().all()
        if not rows:
            items.append({"query": term, "status": "not_found"})
        elif rows[0]["match_count"] > 1:
            fields = ("id", "company", "title", "location", "url", "first_seen_at")
            candidates = [_record(row) for row in rows]
            items.append({"query": term, "status": "ambiguous", "match_count": rows[0]["match_count"],
                          "candidates": [{key: row[key] for key in fields} for row in candidates]})
        else:
            record = _record(rows[0])
            del record["match_count"]
            excerpt = record.pop("description_excerpt")
            if excerpt and excerpt.strip():
                record["source_description"] = {"text": excerpt[:_DESCRIPTION_LIMIT],
                                                "truncated": len(excerpt) > _DESCRIPTION_LIMIT}
            analysis = {}
            for key in ("overview", "benefits"):
                value = record.pop(key)
                if value:
                    analysis[key] = value if len(value) <= 800 else value[:800] + "…"
            if record["analysis_status"] != "missing":
                record["saved_analysis"] = analysis
                summaries.setdefault(rows[0]["id"], []).append(analysis)
            items.append({"query": term, "status": "matched", "record": record})
    if summaries:
        children = load_analysis_details(session, list(summaries))
        for posting_id, analyses in summaries.items():
            for analysis in analyses:
                analysis.update(children[posting_id])
    return items


def _read(session, args, as_of):
    source = _source_filters(args, as_of)
    if args.items:
        source.append(or_(*(_item_filter(item) for item in args.items)))
    analysis = _analysis_filters(args)
    conditions = source + analysis
    source_counts = _coverage(session, source)
    matched = _coverage(session, conditions) if analysis else source_counts
    result = {"operation": args.operation, "scope": "CareerGPS stored public postings and saved job analyses",
              "filters": args.model_dump(mode="json", exclude_none=True,
                                         exclude={"operation", "items", "offset", "limit", "group_by"}),
              "as_of_utc": as_of.isoformat(), "total": matched["postings"],
              "analysis_coverage": {"source_filtered": source_counts, "matched": matched}}
    if args.operation == "list":
        start = args.offset
        query = _select(*_SUMMARY).where(*conditions).order_by(Posting.first_seen_at.desc(), Posting.id)
        # Long source URLs and location strings can otherwise exhaust the shared tool budget.
        records = []
        characters = 0
        for row in session.execute(query.limit(args.limit).offset(start)).mappings():
            record = _record(row)
            size = len(json.dumps(record, ensure_ascii=False))
            if records and characters + size > 32_000:
                break
            records.append(record)
            characters += size
        end = start + len(records)
        result.update(records=records, offset=start, next_offset=end if end < result["total"] else None)
    elif args.operation == "group":
        result.update(_groups(session, args, conditions))
    elif args.operation in ("detail", "compare"):
        result["items"] = _items(session, args.items, conditions)
    return result


def query_job_postings(args: JobPostingQuery, *, session_factory=None) -> dict:
    try:
        if session_factory is None:
            from app.db.session import SessionLocal
            session_factory = SessionLocal
        with ReadOnlyDatabaseSource(session_factory)._session(repeatable=True) as session:
            return _read(session, args, datetime.now(UTC))
    except (SQLAlchemyError, CopilotReadOnlyError):
        raise HTTPException(503, "The CareerGPS job records could not be read.") from None
