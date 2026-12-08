"""Synthetic, offline data-source checks; no real user rows or report artifacts."""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Column, DateTime, JSON, MetaData, String, Table, Uuid, insert, update
from sqlalchemy.orm import sessionmaker

from app.services.copilot.readonly import canonical_hash
from app.services.copilot import reports
from app.services.copilot.reports import ReadOnlyReportSource
from app.services.skill_gaps.run_store import DbRunStore
import tests.test_copilot_readonly as fixtures
import tests.test_skill_gap_entry_level_runs as entry_level_fixtures
from tests.skill_gap_fixtures import CONFIRMED_AT, group_manager
from tests.test_skill_gap_run_ownership import wait_for


class ResumeSnapshotTests(unittest.TestCase):
    def setUp(self):
        # Reuse only the synthetic SQLite fixture, not its inherited test methods.
        self.fixture = fixtures.ReadOnlyResumeSourceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.source = self.fixture.source

    def test_account_lookup_is_private_read_only_and_missing_account_is_403(self):
        self.assertIsNone(self.source.require_account(fixtures.USER))
        with self.assertRaises(HTTPException) as caught:
            self.source.require_account(fixtures.MISSING)
        self.assertEqual(caught.exception.status_code, 403)
        self.fixture.assert_released_without_commit()

    def test_snapshot_preserves_all_confirmed_data_and_uses_the_run_canonical_hash(self):
        snapshot = self.source.get_snapshot(fixtures.USER, "ai_engineer")
        self.assertEqual(snapshot.id, fixtures.RESUME)
        self.assertEqual(snapshot.user_id, fixtures.USER)
        self.assertEqual(snapshot.confirmed_data, self.fixture.saved)
        expected = canonical_hash(self.fixture.saved)
        self.assertEqual(snapshot.resume_hash, expected)
        snapshot.confirmed_data["technical_skills"].append("Changed only in this detached copy")
        self.assertEqual(self.source.get_snapshot(fixtures.USER, "ai_engineer").resume_hash, expected)
        self.fixture.assert_released_without_commit()


class SavedReportTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ReadOnlyResumeSourceTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.snapshot = self.fixture.source.get_snapshot(fixtures.USER, "ai_engineer")
        self.source = ReadOnlyReportSource(self.fixture.source.session_factory)
        self.runs = Table("skill_gap_runs", MetaData(),
            Column("id", Uuid, primary_key=True), Column("user_id", Uuid), Column("resume_id", Uuid),
            Column("job_family", String), Column("resume_hash", String), Column("reviewed_resume_snapshot", JSON),
            Column("calculation_fingerprint", String), Column("status", String), Column("created_at", DateTime),
            Column("completed_at", DateTime), Column("report", JSON))
        self.runs.create(self.fixture.engine)

    def save_run(self, **changes):
        row = dict(id=uuid4(), user_id=self.snapshot.user_id, resume_id=self.snapshot.id,
                   job_family=self.snapshot.job_family, resume_hash=self.snapshot.resume_hash,
                   reviewed_resume_snapshot=self.snapshot.confirmed_data, calculation_fingerprint="b" * 64,
                   status="completed", created_at=CONFIRMED_AT, completed_at=CONFIRMED_AT + timedelta(minutes=1))
        row.update(changes)
        if row["status"] != "completed":
            row["report"] = None
        elif "report" not in row:
            row["report"] = {
                "user_id": str(row["user_id"]), "resume_id": str(row["resume_id"]), "job_family": row["job_family"],
                "database_used": True, "policy_version": "saved-rubric", "priority_order": ["sql"],
                "unscored_skill_ids": ["pending"], "source_index": {"e001": {"text": "SQL"}},
                "limitations": ["Missing evidence does not establish inability."],
                "skills": [{"skill_id": "sql", "skill_name": "SQL", "calculation_state": "scored",
                            "skill_gap": .75, "priority": .3, "resume_evidence_strength": .25},
                           {"skill_id": "pending", "skill_name": "Pending", "calculation_state": "needs_confirmation",
                            "skill_gap": None, "priority": None, "resume_evidence_strength": None}]}
        with self.fixture.engine.begin() as connection:
            connection.execute(insert(self.runs), row)
        return row["id"].hex

    def page_report(self, identifier):
        return DbRunStore(sessionmaker(self.fixture.engine)).load_report(identifier)

    def assert_unavailable(self, identifier, status):
        with self.assertRaises(HTTPException) as caught:
            self.source.get_report(self.snapshot, report_id=identifier)
        self.assertEqual(caught.exception.status_code, status)
        self.assertNotIn("private-", str(caught.exception.detail))

    def test_page_selected_database_report_matches_even_when_a_newer_run_exists(self):
        selected = self.save_run()
        other = self.save_run(created_at=CONFIRMED_AT + timedelta(days=1),
                              completed_at=CONFIRMED_AT + timedelta(days=1, minutes=1),
                              calculation_fingerprint="c" * 64)
        expected = self.page_report(selected)
        answer = self.source.get_report(self.snapshot, report_id=selected)
        self.assertNotEqual(answer["run_id"], other)
        self.assertEqual(answer["run_id"], selected)
        self.assertEqual(answer["calculation_fingerprint"], "b" * 64)
        # No skill in this saved fixture has a usable demand weight.
        self.assertIsNone(answer["match"])
        for key in ("skills", "priority_order", "unscored_skill_ids", "source_index", "limitations"):
            self.assertEqual(answer["report"][key], expected[key])
        self.assertNotIn("user_id", json.dumps(answer))
        self.assertNotIn("reviewed_resume", json.dumps(answer))
        self.assertEqual(self.page_report(selected), expected)
        self.fixture.assert_released_without_commit()

    def check_generated_report(self, manager):
        context = dict(user_id=self.snapshot.user_id, resume_id=self.snapshot.id,
                       reviewed_resume=self.snapshot.confirmed_data, job_family=self.snapshot.job_family)
        run = wait_for(manager, manager.submit(**context, filename=self.snapshot.filename,
                                               confirmed_at=self.snapshot.confirmed_at))
        self.assertEqual(run.status, "completed", run.error)
        # The Gaps route obtains this exact run from manager.latest().
        on_page = manager.latest(**context)
        self.save_run(id=UUID(on_page.id), report=on_page.report)
        selected = self.source.get_report(self.snapshot, report_id=on_page.id)
        self.assertEqual(selected["run_id"], on_page.id)
        self.assertIsNotNone(on_page.match)
        self.assertEqual(selected["match"], on_page.match.model_dump())
        self.assertEqual(selected["report"]["policy_version"], on_page.report["policy_version"])
        self.assertEqual(selected["report"]["priority_order"], on_page.report["priority_order"])
        self.assertEqual([(s["skill_gap"], s["priority"]) for s in selected["report"]["skills"]],
                         [(s["skill_gap"], s["priority"]) for s in on_page.report["skills"]])

    def test_saved_legacy_workflow_report_matches_gaps(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = group_manager(Path(directory))
            try:
                self.check_generated_report(manager)
            finally:
                manager.close()

    def test_saved_entry_level_workflow_report_matches_gaps(self):
        generators = entry_level_fixtures.EntryLevelRunTests()
        generators.setUp()
        self.addCleanup(generators.doCleanups)
        self.check_generated_report(generators.manager())

    def test_no_selected_report_or_unknown_id_never_substitutes_an_existing_report(self):
        self.save_run()
        self.assert_unavailable(None, 404)
        self.assert_unavailable(uuid4().hex, 404)

    def test_foreign_owner_or_direction_cannot_select_report(self):
        self.save_run()
        for changes in ({"user_id": fixtures.OTHER, "resume_id": fixtures.FOREIGN},
                        {"job_family": "software_engineer"}):
            with self.subTest(changes=changes):
                self.assert_unavailable(self.save_run(**changes), 404)

    def test_different_resume_or_version_or_unfinished_run_cannot_fall_back_to_completed(self):
        self.save_run()
        for changes in ({"resume_id": fixtures.SECOND}, {"resume_hash": "f" * 64},
                        {"status": "queued"}, {"status": "running"}, {"status": "failed"}):
            with self.subTest(changes=changes):
                self.assert_unavailable(self.save_run(**changes), 409)

    def test_rechecks_live_destination_and_resume_content_after_first_tool_read(self):
        selected = self.save_run()
        changed = {**self.snapshot.confirmed_data, "technical_skills": ["New confirmed skill"]}
        with self.fixture.engine.begin() as db:
            db.execute(update(self.fixture.resumes).where(self.fixture.resumes.c.id == self.snapshot.id)
                       .values(confirmed_data=changed))
        self.assert_unavailable(selected, 409)
        with self.fixture.engine.begin() as db:
            db.execute(update(self.fixture.resumes).where(self.fixture.resumes.c.id == self.snapshot.id)
                       .values(confirmed_data=self.snapshot.confirmed_data))
            db.execute(update(self.fixture.destinations).where(self.fixture.destinations.c.user_id == self.snapshot.user_id,
                       self.fixture.destinations.c.job_family == self.snapshot.job_family).values(resume_id=fixtures.SECOND))
        self.assert_unavailable(selected, 409)
        self.fixture.assert_released_without_commit()

    def test_corrupt_snapshot_report_owner_or_scores_fail_closed(self):
        selected = self.save_run()
        valid = self.page_report(selected)
        for changes in ({"reviewed_resume_snapshot": {"private-damage": True}},
                        {"report": {**valid, "user_id": str(fixtures.OTHER)}},
                        {"report": {**valid, "resume_id": str(fixtures.SECOND)}},
                        {"report": {**valid, "job_family": "software_engineer"}},
                        {"report": {**valid, "skills": [{**skill, "demand": "invalid"} for skill in valid["skills"]]}},
                        {"report": {**valid, "skills": [{"skill_name": "private-bad-score"}]}}):
            with self.subTest(fields=list(changes)):
                self.assert_unavailable(self.save_run(**changes), 503)
        with patch.object(reports, "MAX_REPORT_CHARACTERS", 100):
            self.assert_unavailable(selected, 503)

    def test_malformed_report_selectors_are_rejected(self):
        for identifier in ("../private", "a" * 31, "A" * 32, 123, ""):
            with self.subTest(identifier=identifier):
                self.assert_unavailable(identifier, 422)


if __name__ == "__main__":
    unittest.main()
