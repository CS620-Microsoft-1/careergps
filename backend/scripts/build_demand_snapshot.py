"""Compute skill demand per role from the newest analyzed postings and save it as a new market snapshot.

Run from backend/ weekly after the job analysis (.github/workflows/ingest-postings.yml) and on every deploy
(deploy/azure.sh), so a snapshot always exists:
    python -m scripts.build_demand_snapshot             # save a new snapshot if the sample changed
    python -m scripts.build_demand_snapshot --dry-run   # print the sample and changes; write nothing

Senior-and-above postings are left out: students apply to internships and early-career roles, and
senior postings outnumber those several times over. Each role uses up to --per-role analyzed postings (all of them when it has fewer), companies taking
turns newest first: every company's newest posting, then every company's second newest, and so on. A
weekly ingest adds its postings in one batch, ordered by company, so plain "newest" would sample only
the last few companies of that batch. They are counted with the frozen rules in scripts/demand_rules
(replay below). A role with fewer than --min-postings analyzed postings stops the run, so a thin sample
never replaces the numbers students see. The API reads the newest snapshot within a few minutes
(app/services/skill_gaps/market.py).
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import func, or_, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models import JobAnalysisQualification, JobPosting, JobPostingAnalysis, MarketDemandRecord  # noqa: E402
from app.services import audit  # noqa: E402
from scripts.demand_rules.compact import Engine, aggregate_compact, posting  # noqa: E402
from scripts.demand_rules.fine import LEVELS  # noqa: E402
from scripts.demand_rules.taxonomy import CATALOG, VERSION  # noqa: E402

PER_ROLE = 400  # about ±5 points on a demand percentage
MIN_POSTINGS = 50
# Untagged and multiple_levels postings stay in: they are mostly open to early-career applicants.
SENIOR_LEVELS = ("senior", "staff", "senior_staff", "principal", "manager")
COUNT_FIELDS = (
    "required_job_count", "preferred_only_job_count", "unspecified_job_count",
    "required_ratio", "preferred_only_ratio", "unspecified_ratio",
)
RULE_ROOT = BACKEND_ROOT / "scripts" / "demand_rules"


def canonical_digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_source(parents: list[dict], qualifications: list[dict]):
    parent = {}
    for row in parents:
        pid = row.get("job_posting_id")
        if not isinstance(pid, str) or not pid or pid in parent:
            raise ValueError("Parent posting IDs must be unique nonempty strings.")
        if row.get("job_family") not in (*CATALOG, None):
            raise ValueError(f"Unknown job family for posting {pid}.")
        parent[pid] = row
    by_job = defaultdict(list)
    for index, row in enumerate(qualifications):
        pid = row.get("job_posting_id")
        if pid not in parent or row.get("level") not in LEVELS:
            raise ValueError(f"Invalid posting reference or qualification level at row {index}.")
        if not isinstance(row.get("value"), str) or not isinstance(row.get("position"), int):
            raise ValueError(f"Qualification row {index} needs text and an integer position.")
        by_job[pid].append((index, row))
    return parent, by_job


def replay(parents: list[dict], qualifications: list[dict], *, source: dict | None = None) -> dict:
    """Count each posting once per core skill, with required > preferred > unspecified. No model calls."""
    parent, by_job = validate_source(parents, qualifications)
    engine = Engine(json.loads((RULE_ROOT / "base_catalog.json").read_text(encoding="utf-8")))
    rules = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(RULE_ROOT.iterdir())
             if path.suffix in (".py", ".json")}
    source = source or {"source_kind": "in_memory", "input_sha256": canonical_digest([parents, qualifications])}
    families = []
    for family in CATALOG:
        ids = sorted(pid for pid, row in parent.items() if row.get("job_family") == family)
        families.append(aggregate_compact(family, [posting(engine, family, pid, by_job.get(pid, [])) for pid in ids]))
    return {"analysis_version": VERSION, "generated_at": datetime.now(timezone.utc).isoformat(),
            "fingerprint": canonical_digest({"analysis_version": VERSION, "rules": rules, "source": source}),
            "job_families": families}


def snapshot_from_analysis(analysis: dict, *, source_sha256: str) -> dict:
    """The six counts/ratios per core skill, in the shape every snapshot is read in."""
    snapshot = {"source_analysis_version": analysis["analysis_version"], "source_fingerprint": analysis["fingerprint"],
                "source_status": "computed", "source_sha256": source_sha256, "families": {}}
    for row in analysis["job_families"]:
        family = row["job_family"]
        expected = {skill["skill_id"] for module in CATALOG[family] for skill in module["skills"]}
        if {skill["skill_id"] for skill in row["skills"]} != expected:
            raise ValueError(f"Core skill IDs do not match the fixed catalog for {family}.")
        snapshot["families"][family] = {
            "total_job_count": row["total_job_count"],
            "skills": {skill["skill_id"]: {key: skill[key] for key in COUNT_FIELDS} for skill in row["skills"]},
        }
    return snapshot


def _window(start: datetime, end: datetime) -> str:
    def day(value: datetime, year: bool) -> str:
        return f"{value:%b} {value.day}" + (f", {value.year}" if year else "")
    return f"first seen {day(start, start.year != end.year)} – {day(end, True)}"


def build(session: Session, *, per_role: int = PER_ROLE, min_postings: int = MIN_POSTINGS) -> tuple[str, dict, dict]:
    """The (fingerprint, snapshot, provenance) of the current sample. Reads only."""
    sampled = []
    for family in CATALOG:
        turn = func.row_number().over(partition_by=JobPosting.company_slug,
                                      order_by=(JobPosting.first_seen_at.desc(), JobPosting.id.desc())).label("turn")
        ranked = (select(JobPostingAnalysis.job_posting_id, JobPostingAnalysis.source_content_hash,
                         JobPosting.first_seen_at, JobPosting.company_slug, turn)
                  .join(JobPosting, JobPosting.id == JobPostingAnalysis.job_posting_id)
                  .where(JobPostingAnalysis.job_family == family,
                         or_(JobPostingAnalysis.seniority.is_(None),
                             JobPostingAnalysis.seniority.not_in(SENIOR_LEVELS))).subquery())
        rows = session.execute(select(ranked).order_by(ranked.c.turn, ranked.c.first_seen_at.desc(),
                                                       ranked.c.job_posting_id.desc()).limit(per_role)).all()
        if len(rows) < min_postings:
            raise ValueError(f"{family} has {len(rows)} analyzed postings; at least {min_postings} are needed.")
        sampled += [(family, row) for row in rows]

    ids = [row.job_posting_id for _, row in sampled]
    qualifications = [
        {"job_posting_id": str(row.job_posting_id), "position": row.position, "value": row.value, "level": row.level,
         "categories": list(row.categories), "evidence": row.evidence}
        for row in session.scalars(select(JobAnalysisQualification).where(JobAnalysisQualification.job_posting_id.in_(ids)))]
    parents = [{"job_posting_id": str(row.job_posting_id), "job_family": family} for family, row in sampled]
    # Same postings at the same text with the same rules -> same fingerprint, so an unchanged week saves nothing.
    source = {"source_kind": "database", "per_role": per_role,
              "sample_sha256": canonical_digest(sorted([str(row.job_posting_id), row.source_content_hash]
                                                       for _, row in sampled))}
    analysis = replay(parents, qualifications, source=source)
    snapshot = snapshot_from_analysis(analysis, source_sha256=source["sample_sha256"])

    seen = [row.first_seen_at for _, row in sampled]
    provenance = {
        "snapshot_generated_at": analysis["generated_at"],
        "source_description": (f"The newest {per_role} analyzed early-career postings per role in the CareerGPS database "
                               "(job_postings_analyses), counted with the frozen demand rules."),
        "posting_window": _window(min(seen), max(seen)),
        "company_coverage": {family: len({row.company_slug for f, row in sampled if f == family}) for family in CATALOG},
        "coverage_limitations": [
            f"Up to {per_role} most recent postings per role by first-seen date; roles with fewer use all of them.",
            "Only the job boards in data/companies.yaml; no geographic filter.",
            "Senior, staff, principal and manager postings are excluded.",
            "The role is the job analysis Agent's classification of each posting.",
        ],
    }
    return analysis["fingerprint"], snapshot, provenance


def save(session: Session, fingerprint: str, snapshot: dict, provenance: dict) -> bool:
    """Add the snapshot unless one with this fingerprint exists; commit. True when added."""
    if session.scalar(select(MarketDemandRecord.id).where(MarketDemandRecord.fingerprint == fingerprint)):
        return False
    session.add(MarketDemandRecord(fingerprint=fingerprint, snapshot=snapshot, provenance=provenance))
    audit.record(session, "demand.snapshot_built", details={
        "fingerprint": fingerprint[:12],
        "sample_sizes": {family: row["total_job_count"] for family, row in snapshot["families"].items()}})
    session.commit()
    return True


def _changes(current: dict, new: dict) -> str:
    lines = []
    for family, row in new["families"].items():
        old = current["families"][family]["skills"]
        moves = sorted(((abs(skill["required_ratio"] - old[skill_id]["required_ratio"]), skill_id,
                         old[skill_id]["required_ratio"], skill["required_ratio"])
                        for skill_id, skill in row["skills"].items()), reverse=True)[:3]
        shown = ", ".join(f"{skill_id} {before:.0%}→{after:.0%}" for _, skill_id, before, after in moves)
        lines.append(f"  {family}: {current['families'][family]['total_job_count']} → {row['total_job_count']} "
                     f"postings; biggest required-share moves: {shown}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--per-role", type=int, default=PER_ROLE, help=f"postings per role (default: {PER_ROLE})")
    parser.add_argument("--min-postings", type=int, default=MIN_POSTINGS,
                        help=f"stop when a role has fewer analyzed postings (default: {MIN_POSTINGS})")
    parser.add_argument("--dry-run", action="store_true", help="print the sample and changes; write nothing")
    args = parser.parse_args(argv)
    if args.per_role < 1 or args.min_postings < 1:
        parser.error("--per-role and --min-postings must be positive")

    from app.db.session import SessionLocal
    from app.services.skill_gaps.market import MarketDataUnavailable, current_market

    try:
        with SessionLocal() as session:
            fingerprint, snapshot, provenance = build(session, per_role=args.per_role, min_postings=args.min_postings)
            print(f"Sample: {provenance['posting_window']}; fingerprint {fingerprint[:12]}")
            try:
                print(_changes(current_market()[0], snapshot))
            except MarketDataUnavailable:
                print("  (no earlier snapshot to compare with)")
            if args.dry_run:
                print("Dry run: nothing saved.")
                return 0
            print("Saved a new snapshot." if save(session, fingerprint, snapshot, provenance)
                  else "Unchanged since the last snapshot; nothing saved.")
    except ValueError as error:
        print(f"Not built: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
