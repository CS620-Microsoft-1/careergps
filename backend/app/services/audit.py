"""The audit log: one audit_log row per data write.

Database writes add their row to the same session before committing, so the write and its record
commit or roll back together:

    audit.record(session, "course.marked_taken", user_id=user_id, target=("school_course", course_id))
    session.commit()

`details` holds ids, statuses, counts and changed field names, never résumé content or field values.
Every write method must record (tests/test_audit.py lists them). Agent calls are in agent_calls; the
audit_events view joins both.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.services import agent_calls

Target = tuple[str, Any]


def record(session: Session, action: str, *, user_id: uuid.UUID | str | None = None,
           target: Target | None = None, details: dict[str, Any] | None = None) -> None:
    """Add one audit_log row to `session`; the caller's commit writes it with the change."""
    from app.models.audit_log import AuditLog

    session.add(AuditLog(**_row(action, user_id, target, details)))


def _row(action: str, user_id: uuid.UUID | str | None, target: Target | None,
         details: dict[str, Any] | None) -> dict[str, Any]:
    owner = user_id if user_id is not None else agent_calls.current_user_id()
    target_type, target_id = target if target is not None else (None, None)
    return {
        "user_id": uuid.UUID(str(owner)) if owner is not None else None,
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id) if target_id is not None else None,
        "details": details or {},
        "source": "api" if agent_calls.in_request() else "script",
    }
