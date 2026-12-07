"""Market demand for display and scoring: the newest row of market_demand_snapshots.

scripts/build_demand_snapshot.py saves one each week, and every deploy builds one before the new API
starts, so a snapshot exists whenever the API runs. current_market() keeps the newest for
CACHE_SECONDS; if the database can't be read it keeps serving the last snapshot it read.
Unit tests install a fixed snapshot (use_snapshot, from tests/__init__.py).
"""
import json
import logging
from threading import Lock
import time

from .assets import ASSET_ROOT
from app.schemas.skill_gap_web import JobFamily

logger = logging.getLogger(__name__)

CACHE_SECONDS = 300

_lock = Lock()
_cached: tuple[dict, dict] | None = None
_cached_at = 0.0
_fixed: tuple[dict, dict] | None = None


class MarketDataUnavailable(RuntimeError):
    """No snapshot has been read yet and the database can't provide one."""


def _newest() -> tuple[dict, dict]:
    from sqlalchemy import select

    from app.db.session import SessionLocal  # Lazy: importing it needs DATABASE_URL.
    from app.models import MarketDemandRecord

    with SessionLocal() as session:
        row = session.scalars(select(MarketDemandRecord).order_by(MarketDemandRecord.generated_at.desc()).limit(1)).first()
    if row is None:
        raise MarketDataUnavailable("No market demand snapshot yet: run python -m scripts.build_demand_snapshot")
    return row.snapshot, row.provenance


def current_market() -> tuple[dict, dict]:
    """(snapshot, provenance) of the newest market demand snapshot."""
    global _cached, _cached_at
    if _fixed is not None:
        return _fixed
    with _lock:
        if _cached is None or time.monotonic() - _cached_at >= CACHE_SECONDS:
            try:
                _cached = _newest()
            except Exception as error:
                if _cached is None:
                    raise MarketDataUnavailable("The market demand snapshot is unavailable") from error
                logger.warning("Market demand not refreshed (%s); serving the last snapshot", type(error).__name__)
            _cached_at = time.monotonic()
        return _cached


def use_snapshot(snapshot: dict | None, provenance: dict | None = None) -> None:
    """Serve this fixed snapshot (tests), or the database again with None; clears the cache."""
    global _fixed, _cached
    with _lock:
        _fixed = (snapshot, provenance) if snapshot is not None else None
        _cached = None


def get_market_demand(family: JobFamily) -> dict:
    catalog = json.loads((ASSET_ROOT / "core_catalog.json").read_text(encoding="utf-8"))
    market, provenance = current_market()
    source = market["families"][family]
    count = source["total_job_count"]
    skills = [dict(skill_id=skill["skill_id"], module_id=module["module_id"], N=count,
                   **source["skills"][skill["skill_id"]])
              for module in catalog["families"][family]["modules"] for skill in module["skills"]]
    return {"job_family": family, "sample_size": count, "core_skill_count": len(skills),
            "source_analysis_version": market["source_analysis_version"],
            "snapshot_fingerprint": market["source_fingerprint"], "skills": skills,
            "responsibilities_available": False, "common_responsibilities": [], "database_used": True,
            "company_coverage": provenance["company_coverage"].get(family),
            **{key: provenance[key] for key in (
                "snapshot_generated_at", "source_description", "posting_window", "coverage_limitations")}}
