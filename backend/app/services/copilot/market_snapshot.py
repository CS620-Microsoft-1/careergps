"""Query the role demand snapshot (rebuilt weekly) that powers Destinations and skill-gap demand weights."""
from fastapi import HTTPException

from app.core.options import JOB_FAMILY_BY_ROLE
from app.schemas.copilot_jobs import MarketSnapshotQuery
from app.schemas.skill_gap_web import MarketDemandSkill, MarketDemandSnapshot
from app.services.copilot.catalog_names import lookup_key
from app.services.skill_gaps import market
from app.services.skill_gaps.assets import ASSET_ROOT
from app.services.skill_gaps.storage import load


# Only map an alias to a skill that the role taxonomy actually tracks. In particular,
# SWE tracks a combined SQL/relational databases category; retain its own ID and label.
_ALIASES = {
    "relational_sql": {"sql"},
    "machine_learning": {"ml"},
    "llm": {"llms"},
}


def _numerator(skill: MarketDemandSkill, metric: str) -> int:
    if metric == "demand":
        return skill.required_job_count + skill.preferred_only_job_count
    return getattr(skill, metric + "_job_count")


def _role_result(snapshot: MarketDemandSnapshot, modules: list[dict], args: MarketSnapshotQuery) -> dict:
    names = {skill["skill_id"]: skill["skill_name"] for module in modules for skill in module["skills"]}
    # Destinations ranks demand by the sum of the two stored ratios. Their individual
    # rounding can separate otherwise identical counts (e.g. two Data Analyst skills).
    def order(skill: MarketDemandSkill):
        if args.metric == "demand":
            return (-(skill.required_ratio + skill.preferred_only_ratio), skill.skill_id)
        return (-_numerator(skill, args.metric), skill.skill_id)

    ranked = sorted(snapshot.skills, key=order)
    if len(ranked) != snapshot.core_skill_count or set(names) != {skill.skill_id for skill in ranked}:
        raise ValueError("Inconsistent snapshot skill set")
    found = set()
    matches = []
    for rank, skill in enumerate(ranked, start=1):
        numerator = _numerator(skill, args.metric)
        if skill.N != snapshot.sample_size or numerator > skill.N:
            raise ValueError("Inconsistent snapshot denominator")
        labels = {lookup_key(skill.skill_id), lookup_key(names[skill.skill_id])} | _ALIASES.get(skill.skill_id, set())
        selectors = [name for name in args.skills if lookup_key(name) in labels]
        if args.skills and not selectors:
            continue
        found.update(selectors)
        matches.append({
            "skill_id": skill.skill_id, "skill_name": names[skill.skill_id],
            "rank_in_role": rank, "numerator": numerator,
            "percent": round(100 * numerator / skill.N, 2),
            "required": skill.required_job_count, "preferred_only": skill.preferred_only_job_count,
            "unspecified": skill.unspecified_job_count,
        })
    end = args.offset + args.limit
    return {
        "role": snapshot.job_family, "sample_size": snapshot.sample_size,
        "company_coverage": snapshot.company_coverage, "tracked_skill_count": snapshot.core_skill_count,
        "matched_skill_count": len(matches), "untracked_skills": [name for name in args.skills if name not in found],
        "skills": matches[args.offset:end], "next_offset": end if end < len(matches) else None,
    }


def query_market_snapshot(args: MarketSnapshotQuery) -> dict:
    """Return each role's own denominator; no posting-level, geographic or current-vacancy data."""
    result = {
        "scope": "CareerGPS role demand snapshot (rebuilt weekly)", "metric": args.metric,
        "numerator_definition": "required + preferred_only" if args.metric == "demand" else args.metric,
        "denominator_definition": "all postings in this role's sample",
        "requested_skills": args.skills, "offset_per_role": args.offset, "limit_per_role": args.limit,
    }
    roles = []
    try:
        catalog = load(ASSET_ROOT / "core_catalog.json")["families"]
        for role_name, family in JOB_FAMILY_BY_ROLE.items():
            if args.roles and family not in args.roles:
                continue
            snapshot = MarketDemandSnapshot.model_validate(market.get_market_demand(family))
            if not roles:
                result.update(snapshot_generated_at=snapshot.snapshot_generated_at,
                              posting_window=snapshot.posting_window, source=snapshot.source_description,
                              coverage_limitations=snapshot.coverage_limitations,
                              snapshot_fingerprint=snapshot.snapshot_fingerprint)
            if (snapshot.job_family != family or snapshot.snapshot_fingerprint != result["snapshot_fingerprint"]
                    or snapshot.snapshot_generated_at != result["snapshot_generated_at"]):
                raise ValueError("Inconsistent snapshot across roles")
            role = _role_result(snapshot, catalog[family]["modules"], args)
            roles.append({"role_name": role_name, **role})
    except (market.MarketDataUnavailable, OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "The saved CareerGPS market snapshot is unavailable.") from None
    return {**result, "roles": roles}
