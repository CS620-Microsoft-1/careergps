"""Compare the saved-plan reader with the Action plan page using offline, synthetic data."""
from datetime import timedelta
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Uuid, insert, select, text

from app.services.copilot.action_plan import ReadOnlyActionPlanSource
from tests import test_copilot_readonly as people
from tests import test_copilot_sources as reports
from tests.skill_gap_fixtures import CONFIRMED_AT


def skill(identifier, priority, *, strength=0.2, required=10, preferred=0):
    return {"skill_id": identifier, "skill_name": identifier, "priority": priority,
            "resume_evidence_strength": strength, "skill_gap": 1 - strength if strength is not None else None,
            "skill_gap_grade": "C" if strength is not None else None,
            "calculation_state": "scored" if strength is not None else "needs_confirmation",
            "demand": {"N": 100, "required_job_count": required, "preferred_only_job_count": preferred}}


class SavedActionPlanTests(unittest.TestCase):
    def setUp(self):
        # Reuse the same selected-report, confirmed-destination, and isolation fixtures as the chat reader.
        self.runs = reports.SavedReportTests()
        self.runs.setUp()
        self.addCleanup(self.runs.doCleanups)
        self.db = self.runs.fixture.engine
        with self.db.begin() as db:
            db.execute(text("ALTER TABLE users ADD COLUMN university TEXT DEFAULT 'Example University'"))
        self.items = Table("plan_items", MetaData(),
            Column("user_id", Uuid, primary_key=True), Column("job_family", String, primary_key=True),
            Column("resource_id", String, primary_key=True), Column("status", String), Column("saved_at", DateTime),
            Column("done_at", DateTime), Column("position", Integer))
        self.items.create(self.db)
        self.source = ReadOnlyActionPlanSource(self.runs.fixture.source.session_factory)
        self.catalog = []
        lookup = patch("app.services.copilot.action_plan.resources_for", return_value=self.catalog)
        self.resources = lookup.start()
        self.addCleanup(lookup.stop)

    def resource(self, identifier, kind="online_course", skills=(), *, alongside=False):
        self.catalog.append({"id": identifier, "type": kind, "title": identifier.title(), "skills": list(skills),
                             "description": "About " + identifier, "provider": "Example", "meta": "",
                             "url": None, "alongside": alongside})

    def save(self, identifier, *, user=people.USER, family="ai_engineer", day=0, completed=None, position=None):
        done_at = CONFIRMED_AT + timedelta(days=completed) if completed is not None else None
        with self.db.begin() as db:
            db.execute(insert(self.items), dict(user_id=user, job_family=family, resource_id=identifier,
                status="done" if done_at is not None else "saved", saved_at=CONFIRMED_AT + timedelta(days=day),
                done_at=done_at, position=position))

    def plan(self, report_id=None):
        return self.source.get_plan(people.USER, "ai_engineer", report_id=report_id)

    def report(self, *skills, **changes):
        snapshot = self.runs.snapshot
        report = {"user_id": str(snapshot.user_id), "resume_id": str(snapshot.id), "job_family": snapshot.job_family,
                  "database_used": True, "skills": list(skills), "priority_order": [],
                  "unscored_skill_ids": [row["skill_id"] for row in skills if row["priority"] is None]}
        return self.runs.save_run(report=report, **changes)

    def ids(self, plan, group):
        return [step["resource_id"] for step in plan[group]]

    def test_page_order_next_completion_and_alongside(self):
        for name, kind, skills in [("course", "online_course", ["strong", "viz"]),
                                   ("cert", "certification", ["viz"]), ("project", "project", ["sql"]),
                                   ("first", "school_course", []), ("second", "online_course", []),
                                   ("club", "student_org", ["viz"]), ("old", "online_course", []),
                                   ("recent", "online_course", [])]:
            self.resource(name, kind, skills, alongside=name == "club")
        self.save("cert", day=1)
        self.save("course", day=2)
        self.save("project", day=3)
        self.save("second", position=2)
        self.save("first", position=1)
        self.save("club")
        self.save("recent", completed=5, position=3)
        self.save("old", completed=4)
        report_id = self.report(skill("sql", 0.2), skill("viz", 0.2, preferred=5), skill("strong", 0.9, strength=0.7))
        # A newer report for this same user orders the gaps differently. The page is viewing report_id.
        self.report(skill("sql", 0.8), skill("viz", 0.1), created_at=CONFIRMED_AT + timedelta(days=2),
                    completed_at=CONFIRMED_AT + timedelta(days=3))
        plan = self.plan(report_id)
        self.assertEqual(self.ids(plan, "done"), ["old", "recent"])
        self.assertEqual(self.ids(plan, "ahead"), ["first", "second", "course", "cert", "project"])
        self.assertEqual(self.ids(plan, "alongside"), ["club"])
        self.assertEqual(plan["next_step"]["title"], "First")
        self.assertEqual(plan["done"][0]["status"], "done")
        self.assertEqual(plan["ahead"][0]["status"], "saved")
        self.assertEqual(plan["ahead"][2]["skill_id"], "viz")
        self.assertEqual((plan["completed_count"], plan["total"]), (2, 8))
        self.runs.fixture.assert_released_without_commit()

    def test_equal_gap_ranks_and_dates_follow_the_page_tiebreaks(self):
        self.resource("later", skills=["sql"])
        self.resource("earlier", skills=["sql"])
        self.resource("same-priority", skills=["viz"])
        self.resource("no-scored-gap", "project", ["pending", "rare"])
        self.save("no-scored-gap")
        self.save("same-priority")
        self.save("later", day=2)
        self.save("earlier", day=1)
        selected = self.report(skill("viz", 0.3), skill("sql", 0.3), skill("rare", 0.8, required=0),
                               skill("pending", None, strength=None))
        plan = self.plan(selected)
        self.assertEqual(self.ids(plan, "ahead"), ["earlier", "later", "same-priority", "no-scored-gap"])
        self.assertEqual(plan["next_step"]["resource_id"], "earlier")

    def test_no_selected_completed_report_uses_page_fallback_not_another_report(self):
        self.resource("project", "project", ["sql"])
        self.resource("course", "online_course", ["viz"])
        self.save("course")
        self.save("project")
        self.report(skill("viz", 0.9), skill("sql", 0.1))
        for status in (None, "queued", "running", "failed"):
            selected = self.runs.save_run(status=status) if status else None
            with self.subTest(status=status):
                self.assertEqual(self.ids(self.plan(selected), "ahead"), ["project", "course"])

    def test_only_visible_saved_items_of_the_signed_in_user_and_selected_role(self):
        for name in ("mine", "foreign", "other-role", "suggestion-only"):
            self.resource(name)
        self.save("mine")
        self.save("foreign", user=people.OTHER)
        self.save("other-role", family="software_engineer")
        self.save("hidden-or-removed")
        with self.db.connect() as db:
            before = db.execute(select(self.items)).all()
        plan = self.plan()
        self.resources.assert_called_once_with("ai_engineer", "Example University")
        self.assertEqual(plan["total"], 1)
        self.assertEqual(self.ids(plan, "ahead"), ["mine"])
        with self.db.connect() as db:
            self.assertEqual(db.execute(select(self.items)).all(), before)
        self.runs.fixture.assert_released_without_commit()

    def test_empty_visible_plan_all_done_and_only_ongoing_are_distinct(self):
        self.save("unlisted")
        self.resource("course")
        self.resource("club", "student_org", alongside=True)
        empty = self.plan()
        self.assertEqual((empty["total"], empty["completed_count"]), (0, 0))
        self.assertIsNone(empty["next_step"])
        self.save("course", completed=3)
        done = self.plan()
        self.assertEqual((done["total"], done["completed_count"]), (1, 1))
        self.assertIsNone(done["next_step"])
        self.save("club")
        ongoing = self.plan()
        self.assertEqual((ongoing["total"], ongoing["completed_count"]), (2, 1))
        self.assertEqual(self.ids(ongoing, "alongside"), ["club"])
        self.assertIsNone(ongoing["next_step"])

    def test_foreign_report_and_unbound_direction_do_not_produce_a_plan(self):
        self.resource("course")
        self.save("course")
        foreign = self.runs.save_run(user_id=people.OTHER, resume_id=people.FOREIGN)
        with self.assertRaises(HTTPException) as error:
            self.plan(foreign)
        self.assertEqual(error.exception.status_code, 404)
        # OTHER does not own a destination for this role even if a stray legacy plan row exists.
        self.save("course", user=people.OTHER, family="software_engineer")
        with self.assertRaises(HTTPException) as error:
            self.source.get_plan(people.OTHER, "software_engineer")
        self.assertEqual(error.exception.status_code, 404)

    def test_database_read_failure_does_not_report_an_empty_plan(self):
        self.items.drop(self.db)
        with self.assertRaises(HTTPException) as error:
            self.plan()
        self.assertEqual(error.exception.status_code, 503)
        self.assertNotIn("SELECT", str(error.exception.detail))
