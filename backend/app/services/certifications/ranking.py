"""Pick the gap skills worth covering and rank certifications (and online courses) by the gap skills they cover."""
from app.schemas.certifications import Certification, CertificationRecommendation

MAX_GAPS = 8
# One row on the Resources page; the rest of the catalog sits under "More certifications".
MAX_RECOMMENDATIONS = 3
# Evidence at or above this is a strength on the Gaps page (frontend lib/career.ts STRONG_STRENGTH),
# so a skill there is never shown as a gap and must not drive a certification pick.
STRONG_STRENGTH = 0.7


def top_gaps(report: dict, limit: int = MAX_GAPS) -> list[dict]:
    """Scored skills the Gaps page shows as gaps, most urgent first. Unscored skills are never guessed."""
    gaps = [skill for skill in report["skills"]
            if skill.get("priority") is not None and (skill.get("skill_gap") or 0) > 0
            and skill.get("resume_evidence_strength") is not None
            and skill["resume_evidence_strength"] < STRONG_STRENGTH]
    gaps.sort(key=lambda skill: (-skill["priority"], skill["skill_id"]))
    return [{"skill_id": skill["skill_id"], "skill_name": skill["skill_name"],
             "skill_gap": skill["skill_gap"], "skill_gap_grade": skill["skill_gap_grade"],
             "priority": skill["priority"]} for skill in gaps[:limit]]


def cover(items: list[tuple[str, list[str]]], gaps: list[dict],
          limit: int = MAX_RECOMMENDATIONS) -> list[tuple[str, list[str]]]:
    """Greedy cover: each pick adds the most not-yet-covered gap priority, so picks don't repeat one skill.

    items are (id, skill ids) in catalog order, which breaks ties. Returns (id, the gap skills it covers).
    """
    priority = {gap["skill_id"]: gap["priority"] for gap in gaps}
    remaining = list(items)
    covered: set[str] = set()
    picks = []
    while remaining and len(picks) < limit:
        def gain(item: tuple[str, list[str]]) -> float:
            return sum(priority[skill] for skill in (set(item[1]) & priority.keys()) - covered)
        best = max(remaining, key=lambda item: (gain(item), -remaining.index(item)))
        if gain(best) <= 0:
            break
        skill_ids = [skill for skill in best[1] if skill in priority]
        picks.append((best[0], skill_ids))
        covered.update(skill_ids)
        remaining.remove(best)
    return picks


def rank(certifications: list[Certification], family: str, gaps: list[dict],
         limit: int = MAX_RECOMMENDATIONS) -> list[CertificationRecommendation]:
    """The certifications that cover the most high-priority gaps between them (see cover)."""
    picks = cover([(item.id, item.skills[family]) for item in certifications], gaps, limit)
    return [CertificationRecommendation(certification_id=identifier, skill_ids=skill_ids)
            for identifier, skill_ids in picks]
