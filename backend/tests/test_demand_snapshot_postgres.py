"""Building market demand snapshots from the analysis tables, and the API reading the newest one, against a
real, throwaway Postgres with the real migrations.

Skipped unless CGPS_TEST_DATABASE_URL is set, so CI (no database) skips it. Never point it at the
shared Supabase database: it drops and recreates the public and auth schemas. For example:

    CGPS_TEST_DATABASE_URL=postgresql+psycopg://user:password@127.0.0.1:5433/scratch_db \
        python -m unittest tests.test_demand_snapshot_postgres
"""
from datetime import UTC, datetime, timedelta
import os
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import BACKEND_ROOT
from app.models import JobAnalysisQualification, JobPosting, JobPostingAnalysis, MarketDemandRecord
from app.services.skill_gaps import market
from scripts import build_demand_snapshot as builder

DATABASE_URL = os.environ.get("CGPS_TEST_DATABASE_URL")
NOW = datetime(2026, 12, 5, tzinfo=UTC)
EVIDENCE = [{"source_field": "description_text", "quote": "Python"}]


@unittest.skipUnless(DATABASE_URL, "set CGPS_TEST_DATABASE_URL to a throwaway local Postgres to run")
class DemandSnapshotPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if "supabase" in DATABASE_URL:
            raise RuntimeError("CGPS_TEST_DATABASE_URL points at Supabase; use a throwaway local database")
        cls.engine = create_engine(DATABASE_URL)
        with cls.engine.begin() as connection:
            connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public"))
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
            connection.execute(text("TRUNCATE job_postings, market_demand_snapshots, audit_log CASCADE"))
        self.counter = 0
        self.addCleanup(market.use_snapshot, *market.current_market())

    def add(self, family="software_engineer", *, company="acme", minutes_ago=0, requirement="Python",
            seniority=None) -> uuid.UUID:
        """One analyzed posting with one required qualification."""
        self.counter += 1
        posting_id, seen = uuid.uuid4(), NOW - timedelta(minutes=minutes_ago)
        with self.Session() as session:
            session.add(JobPosting(id=posting_id, source="greenhouse", external_id=str(self.counter),
                                   company_slug=company, company_name=company, company_tier="other",
                                   title="Engineer", description_text=f"Must know {requirement}.",
                                   url=f"https://example.test/{self.counter}", first_seen_at=seen,
                                   last_seen_at=seen, content_hash=f"h{self.counter}"))
            session.flush()
            session.add(JobPostingAnalysis(job_posting_id=posting_id, job_family=family, source_content_hash=f"h{self.counter}",
                                           seniority=seniority, agent_version="job-analysis-agent 3", analyzed_at=NOW))
            session.flush()
            session.add(JobAnalysisQualification(job_posting_id=posting_id, position=0, value=f"Must know {requirement}.",
                                                 evidence=EVIDENCE, level="required", categories=["skill"]))
            session.commit()
        return posting_id

    def fill(self, per_family=3) -> None:
        for family in ("software_engineer", "data_analyst", "ai_engineer"):
            for index in range(per_family):
                self.add(family, company=f"{family}-{index}")

    def build(self, **options):
        with self.Session() as session:
            return builder.build(session, **{"min_postings": 1, **options})

    def test_companies_take_turns_so_one_batch_cant_dominate(self) -> None:
        for minute in range(5):
            self.add(company="big", minutes_ago=minute)  # the five newest postings
        self.add(company="small", minutes_ago=60)
        self.fill(1)
        _, snapshot, provenance = self.build(per_role=3)
        self.assertEqual(3, snapshot["families"]["software_engineer"]["total_job_count"])
        # Plain "newest" would take three from big; turns take big, software_engineer-0 and small.
        self.assertEqual(3, provenance["company_coverage"]["software_engineer"])
        self.assertTrue(provenance["posting_window"].startswith("first seen "))

    def test_senior_postings_are_left_out(self) -> None:
        self.fill(1)
        for level in ("intern", "new_grad", "multiple_levels", "senior", "staff", "principal"):
            self.add(company=level, seniority=level)
        _, snapshot, _ = self.build()
        # fill's untagged posting plus intern, new_grad and multiple_levels.
        self.assertEqual(4, snapshot["families"]["software_engineer"]["total_job_count"])

    def test_a_thin_role_stops_the_build(self) -> None:
        self.fill(2)
        with self.assertRaises(ValueError):
            self.build(min_postings=3)

    def test_an_unchanged_sample_saves_nothing_and_a_changed_one_saves(self) -> None:
        self.fill()
        with self.Session() as session:
            self.assertTrue(builder.save(session, *builder.build(session, min_postings=1)))
            self.assertFalse(builder.save(session, *builder.build(session, min_postings=1)))
        self.add(company="new")
        with self.Session() as session:
            self.assertTrue(builder.save(session, *builder.build(session, min_postings=1)))
            self.assertEqual(2, session.scalar(select(func.count()).select_from(MarketDemandRecord)))
            self.assertEqual(2, session.scalar(text("SELECT count(*) FROM audit_log WHERE action = 'demand.snapshot_built'")))

    def test_the_api_reads_the_newest_snapshot(self) -> None:
        market.use_snapshot(None)
        with patch("app.db.session.SessionLocal", self.Session):
            with self.assertRaises(market.MarketDataUnavailable):  # empty table
                market.current_market()
            self.fill()
            with self.Session() as session:
                fingerprint, snapshot, provenance = builder.build(session, min_postings=1)
                builder.save(session, fingerprint, snapshot, provenance)
            market.use_snapshot(None)  # clears the cache
            demand = market.get_market_demand("software_engineer")
        self.assertEqual((True, 3, fingerprint), (demand["database_used"], demand["sample_size"],
                                                   demand["snapshot_fingerprint"]))
        self.assertEqual(provenance["posting_window"], demand["posting_window"])


if __name__ == "__main__":
    unittest.main()
