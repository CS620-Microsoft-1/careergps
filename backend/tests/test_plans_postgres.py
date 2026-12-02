"""plan_items against a real, throwaway Postgres with the real migrations.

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
from app.services import plans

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
            connection.execute(text("TRUNCATE plan_items, audit_log, users, auth.users CASCADE"))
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


if __name__ == "__main__":
    unittest.main()
