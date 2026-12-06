"""Market demand for display and scoring: the newest database snapshot, else the shipped files.

scripts/build_demand_snapshot.py saves a snapshot to market_demand_snapshots each week. current_market()
keeps the newest one for CACHE_SECONDS. While the table is empty, missing (migration not applied) or
unreachable, it serves data/market_snapshot.json and market_provenance.json and logs why.
Unit tests read the files only (tests/__init__.py calls use_files()).
"""
import json
import logging
from pathlib import Path
from threading import Lock
import time

from .assets import ASSET_ROOT
from app.schemas.skill_gap_web import JobFamily

logger = logging.getLogger(__name__)

SNAPSHOT_ROOT = ASSET_ROOT
CACHE_SECONDS = 300

_lock = Lock()
_cached: tuple[dict, dict, bool] | None = None
_cached_at = 0.0
_files_only = False


def _files(root: Path = SNAPSHOT_ROOT) -> tuple[dict, dict, bool]:
    def load(name: str) -> dict:
        return json.loads((root / name).read_text(encoding="utf-8"))
    return load("market_snapshot.json"), load("market_provenance.json"), False


def _newest() -> tuple[dict, dict, bool]:
    try:
        from sqlalchemy import select

        from app.db.session import SessionLocal  # Lazy: importing it needs DATABASE_URL.
        from app.models import MarketDemandRecord

        with SessionLocal() as session:
            row = session.scalars(select(MarketDemandRecord)
                                  .order_by(MarketDemandRecord.generated_at.desc()).limit(1)).first()
    except Exception as error:
        logger.warning("Market demand not read from the database (%s); using the shipped snapshot",
                       type(error).__name__)
        return _files()
    return (row.snapshot, row.provenance, True) if row is not None else _files()


def current_market() -> tuple[dict, dict, bool]:
    """(snapshot, provenance, from_database), the same shapes as the shipped files."""
    global _cached, _cached_at
    with _lock:
        if _cached is None or time.monotonic() - _cached_at >= CACHE_SECONDS:
            _cached, _cached_at = (_files() if _files_only else _newest()), time.monotonic()
        return _cached


def use_files(files_only: bool = True) -> None:
    """Serve only the shipped files (tests), or the database again; clears the cache."""
    global _files_only, _cached
    with _lock:
        _files_only, _cached = files_only, None


def get_market_demand(family: JobFamily, root: Path = SNAPSHOT_ROOT) -> dict:
    catalog = json.loads((root / "core_catalog.json").read_text(encoding="utf-8"))
    market, provenance, from_database = current_market() if root == SNAPSHOT_ROOT else _files(root)
    source = market["families"][family]
    count = source["total_job_count"]
    skills = [dict(skill_id=skill["skill_id"], module_id=module["module_id"], N=count,
                   **source["skills"][skill["skill_id"]])
              for module in catalog["families"][family]["modules"] for skill in module["skills"]]
    return {"job_family": family, "sample_size": count, "core_skill_count": len(skills),
            "source_analysis_version": market["source_analysis_version"],
            "snapshot_fingerprint": market["source_fingerprint"], "skills": skills,
            "responsibilities_available": False, "common_responsibilities": [], "database_used": from_database,
            "company_coverage": provenance["company_coverage"].get(family),
            **{key: provenance[key] for key in (
                "snapshot_generated_at", "source_description", "posting_window", "coverage_limitations")}}
