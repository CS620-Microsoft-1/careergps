"""plan_items and saved_plans against a real, throwaway Postgres with the real migrations.

Skipped unless CGPS_TEST_DATABASE_URL is set, so CI (no database) skips it. Never point it at the
shared Supabase database: it drops and recreates the public and auth schemas. For example:

    CGPS_TEST_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5433/scratch_db \
        python -m unittest tests.test_plans_postgres
"""
import os
import subprocess
import sys
import unittest
import uuid

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.config import BACKEND_ROOT
from app.services import plans, saved_plans

DATABASE_URL = os.environ.get("CGPS_TEST_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "set CGPS_TEST_DATABASE_URL to a throwaway local Postgres to run")
class PlansPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if "supabase" in DATABASE_URL:
            raise RuntimeError("CGPS_TEST_DATABASE_URL points at Supabase; use a throwaway local database")
        cls.engine = create_engine(DATABASE_URL)
        with cls.engine.begin() as connection:
            connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public"))
            # Stand-in for Supabase's auth schema: only what the migrations touch.
            connection.execute(text("DROP SCHEMA IF EXISTS auth CASCADE; CREATE SCHEMA auth"))
            connection.execute(text("CREATE TABLE auth.users (id uuid PRIMARY KEY, created_at timestamptz"
                                    " NOT NULL DEFAULT now(), email_confirmed_at timestamptz)"))
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_ROOT, check=True,
                       capture_output=True,
                       env={**os.environ, "DATABASE_URL": DATABASE_URL, "MIGRATION_DATABASE_URL": DATABASE_URL})
        cls.Session = sessionmaker(bind=cls.engine, autoflush=False, expire_on_commit=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.engine.dispose()

    def setUp(self) -> None:
        with self.engine.begin() as connection:
            connection.execute(text("TRUNCATE saved_plans, plan_items, audit_log, users, auth.users CASCADE"))
        self.user_id = self.add_user()

    def add_user(self) -> uuid.UUID:
        user_id = uuid.uuid4()
        with self.engine.begin() as connection:
            connection.execute(text("INSERT INTO auth.users (id) VALUES (:id)"), {"id": user_id})
            connection.execute(text(
                "INSERT INTO users (id, primary_email, first_name, last_name, target_role, experience_level,"
                " graduation_year, university, preferred_location, terms_accepted_at) VALUES (:id, :email, 'Ada',"
                " 'Lovelace', 'Data Analyst', 'Internship', 2027, 'University of Wisconsin–Madison', 'Madison, WI',"
                " now())"), {"id": user_id, "email": f"{user_id}@example.com"})
        return user_id

    def items(self, family="data_analyst", user_id=None):
        with self.Session() as session:
            return plans.items(session, user_id or self.user_id, family)

    def set(self, resource_id, status, family="data_analyst"):
        with self.Session() as session:
            return plans.set_status(session, self.user_id, family, resource_id, status)

    def test_save_mark_done_undo_and_remove(self) -> None:
        saved = self.set("sqlbolt", "saved")
        self.assertEqual(("sqlbolt", "saved", None), (saved["resource_id"], saved["status"], saved["done_at"]))
        done = self.set("sqlbolt", "done")
        self.assertEqual(saved["saved_at"], done["saved_at"])  # the first save time stays
        self.assertIsNotNone(done["done_at"])
        self.assertEqual(done["done_at"], self.set("sqlbolt", "done")["done_at"])  # done again keeps the first time
        undone = self.set("sqlbolt", "saved")
        self.assertIsNone(undone["done_at"])
        self.assertEqual([undone], self.items())
        with self.Session() as session:
            plans.remove(session, self.user_id, "data_analyst", "sqlbolt")
            plans.remove(session, self.user_id, "data_analyst", "sqlbolt")  # nothing left: no error, no record
        self.assertEqual([], self.items())
        with self.engine.connect() as connection:
            actions = connection.execute(text("SELECT action FROM audit_log WHERE user_id = :id ORDER BY created_at"),
                                         {"id": self.user_id}).scalars().all()
        self.assertEqual(4 * ["plan.item_saved"] + ["plan.item_removed"], actions)

    def test_plans_are_per_student_and_role_in_save_order(self) -> None:
        self.set("sqlbolt", "saved")
        self.set("mode-sql-tutorial", "saved")
        self.set("sqlbolt", "saved", family="software_engineer")
        self.assertEqual(["sqlbolt", "mode-sql-tutorial"], [item["resource_id"] for item in self.items()])
        self.assertEqual(["sqlbolt"], [item["resource_id"] for item in self.items("software_engineer")])
        self.assertEqual([], self.items(user_id=self.add_user()))

    def suggest(self, steps, alongside=()):
        with self.Session() as session:
            return plans.save_suggested(session, self.user_id, "data_analyst", list(steps), list(alongside))

    def positions(self):
        return {item["resource_id"]: item["position"] for item in self.items()}

    def test_a_suggested_plan_numbers_its_steps_in_order(self) -> None:
        returned = self.suggest(["mode-sql-tutorial", "sqlbolt"], ["club"])
        self.assertEqual({"mode-sql-tutorial": 1, "sqlbolt": 2, "club": None}, self.positions())
        self.assertEqual(returned, self.items())
        self.assertEqual({"saved"}, {item["status"] for item in returned})
        self.assertIsNone(self.set("club", "saved")["position"])  # a single save sets none

    def test_a_new_suggested_plan_clears_the_old_positions(self) -> None:
        # Review on PR #58: plan A's x, y must not stay ahead after plan B is added.
        self.suggest(["x", "y"])
        self.set("by_gap", "saved")
        self.suggest(["z", "w"])
        self.assertEqual({"x": None, "y": None, "by_gap": None, "z": 1, "w": 2}, self.positions())

    def test_a_suggested_plan_keeps_done_items_done_and_done_keeps_the_position(self) -> None:
        done = self.set("sqlbolt", "done")
        self.suggest(["sqlbolt", "x"])
        item = next(item for item in self.items() if item["resource_id"] == "sqlbolt")
        self.assertEqual(("done", done["done_at"], done["saved_at"], 1),
                         (item["status"], item["done_at"], item["saved_at"], item["position"]))
        self.assertEqual(2, self.set("x", "done")["position"])
        with self.engine.connect() as connection:
            actions = connection.execute(text("SELECT action FROM audit_log WHERE user_id = :id"),
                                         {"id": self.user_id}).scalars().all()
        self.assertEqual(1, actions.count("plan.suggested_saved"))

    def test_database_rules(self) -> None:
        self.set("sqlbolt", "done")
        with self.engine.connect() as connection:
            with self.assertRaises(IntegrityError):  # done needs done_at, saved must not have one
                connection.execute(text("UPDATE plan_items SET done_at = NULL"))
            connection.rollback()
            with self.assertRaises(IntegrityError):
                connection.execute(text("UPDATE plan_items SET job_family = 'chef'"))
            connection.rollback()
            with self.assertRaises(IntegrityError):
                connection.execute(text("UPDATE plan_items SET position = 0"))
            connection.rollback()
        with self.engine.begin() as connection:  # deleting the account deletes its plan
            connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": self.user_id})
        self.assertEqual([], self.items())

    # ── saved_plans ─────────────────────────────────────────────────────────────────────────────

    def plan_data(self, **changes):
        return {"job_family": "data_analyst", "title": "SQL first", "summary": "SQL is your biggest gap.",
                "mode": "full", "skill_ids": ["sql", "data_analysis"], "source": "agent",
                "skill_gap_run_id": str(uuid.uuid4()),
                "steps": [{"resource_id": "sqlbolt", "skill_ids": ["sql"], "reason": "Learn SQL first."},
                          {"resource_id": "uw-cs-564", "skill_ids": ["sql"], "reason": "Then model data."}],
                "alongside": [{"resource_id": "club", "skill_ids": ["data_analysis"], "reason": ""}], **changes}

    def save_plan(self, **changes):
        with self.Session() as session:
            return saved_plans.create(session, self.user_id, self.plan_data(**changes))

    def actions(self):
        with self.engine.connect() as connection:
            return connection.execute(text("SELECT action FROM audit_log WHERE user_id = :id ORDER BY created_at"),
                                      {"id": self.user_id}).scalars().all()

    def test_saving_a_plan_keeps_the_snapshot_and_adds_its_resources(self) -> None:
        self.set("mode-sql-tutorial", "saved")
        saved = self.save_plan()
        self.assertIsInstance(saved["id"], uuid.UUID)  # gen_random_uuid() default
        self.assertEqual(["Learn SQL first.", "Then model data."], [step["reason"] for step in saved["steps"]])
        self.assertIsNone(saved["archived_at"])
        self.assertEqual({"sqlbolt": 1, "uw-cs-564": 2, "club": None, "mode-sql-tutorial": None}, self.positions())
        with self.Session() as session:
            self.assertEqual([saved], saved_plans.list_for(session, self.user_id, "data_analyst"))
            self.assertEqual(saved, saved_plans.get(session, self.user_id, saved["id"]))
            self.assertIsNone(saved_plans.get(session, self.add_user(), saved["id"]))  # someone else's
            self.assertEqual([], saved_plans.list_for(session, self.user_id, "software_engineer"))
        self.assertEqual(["plan.item_saved", "plan.saved"], self.actions())

    def test_a_failed_save_keeps_neither_the_snapshot_nor_the_resources(self) -> None:
        with self.assertRaises(IntegrityError):
            self.save_plan(title=" ")  # the snapshot's CHECK fails
        # The snapshot row is inserted, then a plan_items CHECK fails: the whole transaction rolls back.
        with self.assertRaises(IntegrityError):
            self.save_plan(steps=[{"resource_id": "sqlbolt", "skill_ids": ["sql"], "reason": ""},
                                  {"resource_id": " ", "skill_ids": ["sql"], "reason": ""}])
        self.assertEqual([], self.items())
        with self.Session() as session:
            self.assertEqual([], saved_plans.list_for(session, self.user_id, "data_analyst"))
        self.assertEqual([], self.actions())

    def test_plans_are_listed_newest_first(self) -> None:
        first = self.save_plan(title="First")
        second = self.save_plan(title="Second")
        with self.Session() as session:
            listed = saved_plans.list_for(session, self.user_id, "data_analyst")
        self.assertEqual([second["id"], first["id"]], [saved["id"] for saved in listed])

    def test_archive_keeps_the_first_time_and_restore_clears_it(self) -> None:
        saved = self.save_plan()
        with self.Session() as session:
            archived = saved_plans.set_archived(session, self.user_id, saved["id"], True)
            again = saved_plans.set_archived(session, self.user_id, saved["id"], True)
            self.assertIsNotNone(archived["archived_at"])
            self.assertEqual(archived["archived_at"], again["archived_at"])
            self.assertIsNone(saved_plans.set_archived(session, self.user_id, saved["id"], False)["archived_at"])
            self.assertIsNone(saved_plans.set_archived(session, self.add_user(), saved["id"], True))
        self.assertEqual(["plan.saved", "plan.archived", "plan.unarchived"], self.actions())

    def test_follow_puts_the_order_back_and_keeps_done(self) -> None:
        first = self.save_plan()
        self.set("sqlbolt", "done")
        self.save_plan(title="Other", steps=[{"resource_id": "uw-cs-564", "skill_ids": ["sql"], "reason": ""}],
                       alongside=[])
        self.assertEqual({"sqlbolt": None, "uw-cs-564": 1, "club": None}, self.positions())
        with self.Session() as session:
            saved_plans.follow(session, self.user_id, first["id"], {"sqlbolt", "uw-cs-564", "club"})
            with self.assertRaises(saved_plans.NothingToFollow):
                saved_plans.follow(session, self.user_id, first["id"], {"club"})
        self.assertEqual({"sqlbolt": 1, "uw-cs-564": 2, "club": None}, self.positions())
        self.assertEqual("done", next(i for i in self.items() if i["resource_id"] == "sqlbolt")["status"])

    def test_delete_keeps_the_saved_resources(self) -> None:
        saved = self.save_plan()
        with self.Session() as session:
            self.assertFalse(saved_plans.remove(session, self.add_user(), saved["id"]))  # someone else's
            self.assertTrue(saved_plans.remove(session, self.user_id, saved["id"]))
            self.assertFalse(saved_plans.remove(session, self.user_id, saved["id"]))
            self.assertEqual([], saved_plans.list_for(session, self.user_id, "data_analyst"))
        self.assertEqual(3, len(self.items()))

    def test_saved_plan_database_rules(self) -> None:
        saved = self.save_plan()
        for statement in ("UPDATE saved_plans SET mode = 'fastest'", "UPDATE saved_plans SET source = 'user'",
                          "UPDATE saved_plans SET job_family = 'chef'", "UPDATE saved_plans SET skill_ids = '{}'",
                          "UPDATE saved_plans SET steps = '[]'::jsonb", "UPDATE saved_plans SET steps = '{}'::jsonb",
                          "UPDATE saved_plans SET alongside = '{}'::jsonb",
                          "UPDATE saved_plans SET title = repeat('x', 201)",
                          "UPDATE saved_plans SET summary = repeat('x', 1001)"):
            with self.subTest(statement), self.engine.connect() as connection:
                with self.assertRaises(IntegrityError):
                    connection.execute(text(statement))
        with self.engine.connect() as connection:
            self.assertTrue(connection.execute(text(
                "SELECT relrowsecurity FROM pg_class WHERE relname = 'saved_plans'")).scalar_one())
        with self.engine.begin() as connection:  # deleting the account deletes its saved plans
            connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": self.user_id})
        with self.Session() as session:
            self.assertIsNone(saved_plans.get(session, self.user_id, saved["id"]))


if __name__ == "__main__":
    unittest.main()
