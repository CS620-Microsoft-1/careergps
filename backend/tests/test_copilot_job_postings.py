"""Offline checks for search, coverage and comparisons of public posting records."""
from datetime import UTC, date, datetime, timedelta
import json
import unittest
from unittest.mock import patch
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Column, DateTime, MetaData, String, Table, Uuid, create_engine, event
from sqlalchemy.orm import sessionmaker

from app.models.job_posting import JobPosting
from app.schemas.copilot_jobs import JobPostingQuery
from app.services.copilot.job_postings import query_job_postings

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)
ONE, TWO, THREE, FOUR = [UUID(int=number) for number in range(1, 5)]


class JobPostingQueryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        self.factory = sessionmaker(self.engine)
        JobPosting.__table__.create(self.engine)
        metadata = MetaData()
        analyses = Table("job_postings_analyses", metadata, Column("job_posting_id", Uuid, primary_key=True),
                         Column("job_family", String), Column("seniority", String), Column("role_overview", String),
                         Column("benefits", String), Column("source_content_hash", String), Column("analyzed_at", DateTime))
        qualifications = Table("job_analysis_qualifications", metadata, Column("job_posting_id", Uuid),
                               Column("value", String), Column("level", String))
        metadata.create_all(self.engine)
        with self.engine.begin() as connection:
            for job, title, company, age, workplace, closed in (
                    (ONE, "Data Engineer", "Acme", 1, "remote", False),
                    (TWO, "Data Engineer", "Acme Plus", 4, "hybrid", False),
                    (THREE, "Engineer_100%", "Acme", 3, "remote", True),
                    (FOUR, "Research Engineer", "Acme", 10, None, False)):
                connection.execute(JobPosting.__table__.insert().values(
                    id=job, source="lever", external_id=str(job.int), company_slug=company.lower().replace(" ", "-"),
                    company_name=company, company_tier="sample", title=title, country="US", location="Madison",
                    workplace_type=workplace, description_text="Maintain the build platform. Experience with CI is required.",
                    salary_min=40, salary_currency="USD", salary_interval="hour",
                    url=f"https://example.test/jobs/{job.int}", first_seen_at=NOW - timedelta(days=age),
                    last_seen_at=NOW, closed_at=NOW if closed else None, content_hash="hash"))
            connection.execute(analyses.insert(), [
                {"job_posting_id": job, "source_content_hash": fingerprint, "job_family": "data_analyst",
                 "seniority": "entry_level", "role_overview": "Stored overview", "analyzed_at": NOW}
                for job, fingerprint in ((ONE, "hash"), (TWO, "old"), (THREE, None))])
            connection.execute(qualifications.insert(), [
                {"job_posting_id": job, "value": text, "level": level} for job, text, level in (
                    (ONE, "Python and SQL", "required"), (ONE, "SQL experience", "required"),
                    (TWO, "NoSQL", "required"), (TWO, "SQL", "preferred"))])

    def ask(self, operation, **options):
        return query_job_postings(JobPostingQuery(operation=operation, **options), session_factory=self.factory)

    def test_counts_distinguish_missing_and_stale_with_coverage_before_derived_filters(self):
        result = self.ask("count")
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["analysis_coverage"]["source_filtered"], dict(postings=4, with_saved_analysis=3,
                                                                            current=1, stale=1, unknown=1, missing=1))
        required = self.ask("count", qualification="SQL", qualification_level="required")
        self.assertEqual(required["total"], 1)
        self.assertEqual(required["analysis_coverage"]["source_filtered"]["postings"], 4)
        self.assertEqual(required["analysis_coverage"]["matched"]["current"], 1)
        self.assertEqual(self.ask("count", role="data_analyst", analysis_status="available")["total"], 3)
        self.assertEqual(self.ask("count", company="Acme", qualification="absent")["total"], 0)

    def test_filtered_lists_use_stored_status_first_seen_and_literal_search(self):
        result = self.ask("list", company="ACME", location="diso", country="us", workplace_type="remote",
                          first_seen_from=date(2026, 12, 3), first_seen_to=date(2026, 12, 5), limit=1)
        self.assertEqual((result["total"], result["records"][0]["id"], result["next_offset"]), (2, str(ONE), 1))
        second = self.ask("list", company="Acme", workplace_type="remote", offset=1, limit=1)
        self.assertEqual(second["records"][0]["status"], "closed")
        self.assertEqual(self.ask("count", title="_100%", status="closed")["total"], 1)
        self.assertEqual(self.ask("count", title="_100%", status="open")["total"], 0)
        with patch("app.services.copilot.job_postings.datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW
            self.assertEqual(self.ask("count", days=3)["total"], 2)
        json.dumps(result, allow_nan=False)
        self.assertNotIn("description_text", result["records"][0])
        self.assertNotIn("source_description", result["records"][0])

    def test_groups_cover_each_posting_once_and_include_unknown_values(self):
        groups = self.ask("group", group_by="workplace_type", limit=1)
        self.assertEqual(groups["groups"], [{"value": "remote", "count": 2}])
        self.assertEqual((groups["group_count"], groups["next_offset"]), (3, 1))
        roles = self.ask("group", group_by="role")
        self.assertEqual(roles["groups"], [{"value": "data_analyst", "count": 3}, {"value": None, "count": 1}])
        state = self.ask("group", group_by="analysis_status", role="data_analyst")
        self.assertEqual({g["value"] for g in state["groups"]}, {"current", "stale", "unknown"})

    def test_details_batch_selected_analyses_and_resolve_ambiguous_or_missing_selectors(self):
        with patch("app.services.copilot.job_postings.load_analysis_details",
                   return_value={ONE: {"responsibilities": [{"value": "Stored responsibility"}]}}) as children:
            items = self.ask("compare", items=["Acme | Data Engineer", "https://example.test/jobs/4"])["items"]
            children.assert_called_once()
            self.assertEqual(children.call_args.args[1], [ONE])
            first, second = [item["record"] for item in items]
            self.assertEqual(first["saved_analysis"]["overview"], "Stored overview")
            self.assertEqual(first["saved_analysis"]["responsibilities"][0]["value"], "Stored responsibility")
            self.assertEqual((first["salary_min"], first["salary_currency"], first["salary_interval"]), (40, "USD", "hour"))
            self.assertEqual(second["analysis_status"], "missing")
            self.assertNotIn("saved_analysis", second)
            self.assertEqual(second["source_description"], {
                "text": "Maintain the build platform. Experience with CI is required.", "truncated": False})
            self.assertIn("url", second)
            self.assertIn("last_seen_at", second)
            children.reset_mock()
            items = self.ask("compare", items=["Data Engineer", str(UUID(int=19))])["items"]
            self.assertEqual([(item["status"], item.get("match_count")) for item in items],
                             [("ambiguous", 2), ("not_found", None)])
            self.assertEqual({r["id"] for r in items[0]["candidates"]}, {str(ONE), str(TWO)})
            self.assertNotIn("Maintain the build platform", json.dumps(items))
            children.assert_not_called()

    def test_stale_analysis_keeps_current_source_separate_and_marks_long_or_missing_text(self):
        description = "Experience with build systems. " + "a" * 8_000
        table = JobPosting.__table__
        with self.engine.begin() as conn:
            conn.execute(table.update().where(table.c.id == TWO).values(description_text=description))
            conn.execute(table.update().where(table.c.id == FOUR).values(description_text="  "))
        with patch("app.services.copilot.job_postings.load_analysis_details", return_value={TWO: {}}):
            stale, empty = [item["record"] for item in self.ask("compare", items=[str(TWO), str(FOUR)])["items"]]
        self.assertEqual(stale["analysis_status"], "stale")
        self.assertEqual(stale["saved_analysis"]["overview"], "Stored overview")
        self.assertEqual(stale["source_description"], {"text": description[:8000], "truncated": True})
        self.assertNotIn("source_description", empty)
        self.assertNotIn("saved_analysis", empty)

    def test_detail_by_title_with_punctuation_and_company_returns_the_stored_posting(self):
        title = "Software Engineer | Build Platform"
        with self.engine.begin() as conn:
            conn.execute(JobPosting.__table__.update().where(JobPosting.id == FOUR).values(title=title))
        result = self.ask("detail", title=title, company="Acme", items=[title])
        record = result["items"][0]["record"]
        self.assertEqual((record["title"], record["company"]), (title, "Acme"))
        self.assertIn("Experience with CI", record["source_description"]["text"])

    def test_reader_never_writes_or_reads_private_tables_and_db_failure_is_not_a_zero_count(self):
        statements = []
        event.listen(self.engine, "before_cursor_execute", lambda c, cur, stmt, *a: statements.append(stmt.lower()))
        self.ask("list", analysis_status="missing")
        self.assertTrue(statements)
        self.assertTrue(all("select " in stmt and "resume" not in stmt and "users" not in stmt for stmt in statements))
        with self.engine.begin() as conn:
            conn.exec_driver_sql("drop table job_postings_analyses")
        with self.assertRaises(HTTPException) as unavailable:
            self.ask("count")
        self.assertEqual(unavailable.exception.status_code, 503)
