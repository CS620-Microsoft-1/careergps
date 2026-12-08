"""Paid Agent answers cached per Skill Gap run: the project picks and the action plans.

The API keeps them in run_cache (DbRunCache), so they survive a redeploy and every replica sees them,
and deleting a run (or its account) deletes them. Tests and local tools use JSON files (JsonRunCache),
laid out as before. Both are best effort: a read or write that fails is logged and counts as a miss,
so a broken cache never costs the student an answer, only another Agent call.
"""
from functools import lru_cache
import logging
from pathlib import Path
import re
from typing import Callable, Literal, Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import BACKEND_ROOT, PROJECT_PICKS_SUBDIR
from app.models import RunCacheRecord
from app.services.skill_gaps.storage import load, save_json

logger = logging.getLogger(__name__)

Kind = Literal["project_picks", "action_plan"]
_RUN_ID = re.compile(r"[0-9a-f]{32}\Z")
_KEY = re.compile(r"[0-9a-f]{64}\Z")


class RunCache(Protocol):
    def get(self, run_id: str, kind: Kind, key: str = "") -> dict | None: ...
    def put(self, run_id: str, kind: Kind, value: dict, key: str = "") -> None: ...


class JsonRunCache:
    """project_recommendations/skill_ids/<run>.json and action_plans/<run>/<key>.json under root."""

    def __init__(self, root: Path = BACKEND_ROOT / "local_results") -> None:
        self.root = Path(root)

    def _path(self, run_id: str, kind: Kind, key: str) -> Path:
        # Ids become path parts, so anything else is refused before a path is built.
        if not _RUN_ID.fullmatch(run_id):
            raise ValueError("Unexpected run id")
        if kind == "project_picks":
            return self.root / PROJECT_PICKS_SUBDIR / f"{run_id}.json"
        if not _KEY.fullmatch(key):
            raise ValueError("Unexpected cache key")
        return self.root / "action_plans" / run_id / f"{key}.json"

    def get(self, run_id: str, kind: Kind, key: str = "") -> dict | None:
        try:
            value = load(self._path(run_id, kind, key))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            logger.warning("Ignoring an unreadable %s cache", kind)
            return None
        return value if isinstance(value, dict) else None

    def put(self, run_id: str, kind: Kind, value: dict, key: str = "") -> None:
        try:
            save_json(self._path(run_id, kind, key), value)
        except (OSError, ValueError):
            logger.warning("Could not cache the %s for run %s", kind, run_id)


class DbRunCache:
    """Rows of run_cache. Each call uses its own short session, never the caller's."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def get(self, run_id: str, kind: Kind, key: str = "") -> dict | None:
        try:
            with self.session_factory() as session:
                return session.scalar(select(RunCacheRecord.value).where(
                    RunCacheRecord.run_id == UUID(run_id), RunCacheRecord.kind == kind, RunCacheRecord.key == key))
        except (SQLAlchemyError, ValueError):
            logger.warning("Ignoring an unreadable %s cache", kind)
            return None

    def put(self, run_id: str, kind: Kind, value: dict, key: str = "") -> None:
        try:
            with self.session_factory() as session, session.begin():
                # The first answer stays: concurrent requests (another replica) agree on one.
                session.execute(insert(RunCacheRecord)
                                .values(run_id=UUID(run_id), kind=kind, key=key, value=value)
                                .on_conflict_do_nothing(index_elements=["run_id", "kind", "key"]))
        except (SQLAlchemyError, ValueError):
            # Also a run deleted meanwhile (foreign key). Run id only, no answer data.
            logger.warning("Could not cache the %s for run %s", kind, run_id)


@lru_cache(maxsize=1)
def get_run_cache() -> RunCache:
    from app.db.session import SessionLocal
    return DbRunCache(SessionLocal)
