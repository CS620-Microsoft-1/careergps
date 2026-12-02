"""Job analysis results and batch selection against a real, throwaway Postgres with the real migrations.

Skipped unless CGPS_TEST_DATABASE_URL is set, so CI (no database) skips it. Never point it at the
shared Supabase database: it drops and recreates the public and auth schemas. For example:

    CGPS_TEST_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5433/scratch_db \
        python -m unittest tests.test_job_analysis_results_postgres
"""
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import sessionmaker

from app.core.config import BACKEND_ROOT
from app.models import JobAnalysisExclusion, JobAnalysisQualification, JobPosting, JobPostingAnalysis
from app.services import job_analysis_results as results
from app.services.job_posting_analysis_pipeline import JobPostingAnalysisPipeline, ReadOnlyJobPostingSource
from app.services.local_job_analysis_store import LocalJobAnalysisStore
from scripts.job_posting_analysis_worker import run_batch
from tests.test_job_posting_analysis_pipeline import DESCRIPTION, FakeAgent, analysis_fixture

DATABASE_URL = os.environ.get("CGPS_TEST_DATABASE_URL")
NOW = datetime(2026, 12, 1, tzinfo=UTC)


@unittest.skipUnless(DATABASE_URL, "set CGPS_TEST_DATABASE_URL to a throwaway local Postgres to run")
class JobAnalysisResultsPostgresTests(unittest.TestCase):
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
            connection.execute(text("TRUNCATE job_postings, audit_log CASCADE"))
        self.counter = 0

    def add_posting(self, title="Software Engineer", *, company="acme", description=None, days_ago=1) -> dict:
        self.counter += 1
        seen = NOW - timedelta(days=days_ago)
        values = dict(id=uuid.uuid4(), source="greenhouse", external_id=str(self.counter), company_slug=company,
                      company_name=company.title(), company_tier="other", title=title,
                      description_text=description or f"Description {self.counter}. Must have Python or Go.",
                      url=f"https://example.test/{self.counter}", first_seen_at=seen, last_seen_at=seen,
                      content_hash=f"hash-{self.counter}")
        with self.Session() as session:
            session.add(JobPosting(**values))
            session.commit()
        return {"id": str(values["id"]), "content_hash": values["content_hash"]}

    def save(self, posting: dict, label="Python or Go") -> None:
        with self.Session() as session:
            results.save_result(session, posting, analysis_fixture(posting["id"], label=label, include_overview=True),
                                agent_version="13", analyzed_at=NOW)

    def select(self, **options) -> results.Plan:
        with self.Session() as session:
            return results.select_batch(session, now=NOW, **options)

    def scalar(self, statement):
        with self.Session() as session:
            return session.scalar(statement)

    def test_saving_again_replaces_the_analysis_and_its_lists(self) -> None:
        posting = self.add_posting()
        with self.Session() as session:
            results.exclude(session, posting["id"], "failed", posting["content_hash"], error_message="x")
            session.commit()
        self.save(posting)
        self.save(posting, label="Rust")
        with self.Session() as session:
            row = session.get(JobPostingAnalysis, uuid.UUID(posting["id"]))
            values = session.scalars(select(JobAnalysisQualification.value)).all()
        self.assertEqual((posting["content_hash"], "13"), (row.source_content_hash, row.agent_version))
        self.assertEqual(["Must have Rust."], values)
        self.assertEqual(0, self.scalar(select(func.count()).select_from(JobAnalysisExclusion)))

    def test_selection_skips_done_work_and_records_duplicates(self) -> None:
        new = self.add_posting(company="a", description="Same text.")
        copy = self.add_posting(company="b", description="Same text.", days_ago=2)  # older: the duplicate
        done = self.add_posting(company="c")
        self.save(done)
        failed = self.add_posting(company="d")
        with self.Session() as session:
            results.exclude(session, failed["id"], "failed", failed["content_hash"])
            session.commit()
        self.add_posting(company="e", days_ago=120)  # outside the window
        self.add_posting("Recruiter", company="f")

        plan = self.select(per_family=10)
        self.assertEqual([(uuid.UUID(new["id"]), "software_engineer")], plan.chosen)
        self.assertEqual({"software_engineer": 1}, dict(plan.counts))
        with self.Session() as session:
            duplicate = session.get(JobAnalysisExclusion, uuid.UUID(copy["id"]))
        self.assertEqual(("duplicate", uuid.UUID(new["id"])), (duplicate.reason, duplicate.duplicate_of))

        # Next week: the chosen posting was analyzed, nothing changed, nothing costs a call.
        self.save(new)
        self.assertEqual([], self.select(per_family=10).chosen)
        # A changed posting is refreshed; a changed failure is tried again.
        with self.Session() as session:
            session.execute(update(JobPosting).where(JobPosting.id.in_([uuid.UUID(done["id"]), uuid.UUID(failed["id"])]))
                            .values(content_hash="changed"))
            session.commit()
        self.assertEqual({uuid.UUID(done["id"]), uuid.UUID(failed["id"])},
                         {posting_id for posting_id, _ in self.select(per_family=10).chosen})

    def test_the_cap_counts_analyzed_postings_per_role(self) -> None:
        self.save(self.add_posting(company="a"))
        for company in "bcd":
            self.add_posting(company=company)
        self.add_posting("Data Analyst", company="e")
        families = sorted(family for _, family in self.select(per_family=2).chosen)
        self.assertEqual(["data_analyst", "software_engineer"], families)

    def test_a_weekly_run_end_to_end_with_a_fake_agent(self) -> None:
        # Descriptions hold the fake answer's evidence quotes, so the real content checks pass.
        for index in range(5):
            self.add_posting(company=f"c{index}", description=f"{DESCRIPTION} Team {index}.")
        agent = FakeAgent()
        with tempfile.TemporaryDirectory() as directory:
            pipeline = JobPostingAnalysisPipeline(ReadOnlyJobPostingSource(self.Session),
                                                  LocalJobAnalysisStore(Path(directory)), agent,
                                                  results.DatabaseResults(self.Session))
            plan = self.select(per_family=4)
            counts = run_batch(pipeline, [str(posting_id) for posting_id, _ in plan.chosen], concurrency=3)
        self.assertEqual({"succeeded": 4}, dict(counts))
        self.assertEqual(4, len(agent.calls))
        self.assertEqual(4, self.scalar(select(func.count()).select_from(JobPostingAnalysis)))
        self.assertEqual(4, self.scalar(select(func.count()).select_from(JobAnalysisQualification)))
        self.assertEqual([], self.select(per_family=4).chosen)  # the role is full; nothing new to pay for
        self.assertEqual(1, len(self.select(per_family=5).chosen))

    def test_run_summary_and_cascades(self) -> None:
        posting = self.add_posting()
        self.save(posting)
        with self.Session() as session:
            results.record_run(session, {"attempted": 1, "succeeded": 1})
        self.assertEqual("job_analysis.ran", self.scalar(text("SELECT action FROM audit_log")))
        with self.engine.begin() as connection:  # deleting the posting deletes its analysis
            connection.execute(text("DELETE FROM job_postings"))
        self.assertEqual(0, self.scalar(select(func.count()).select_from(JobAnalysisQualification)))


if __name__ == "__main__":
    unittest.main()
