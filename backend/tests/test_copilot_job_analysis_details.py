"""Stored job analysis comparisons and qualification filters in an offline read session."""
from decimal import Decimal
import json
import unittest
from uuid import UUID

from sqlalchemy import Column, Integer, JSON, MetaData, Numeric, String, Table, Uuid, create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models import JobPosting
from app.services.copilot.job_analysis_details import load_analysis_details, qualification_exists
from app.services.copilot.readonly import ReadOnlyDatabaseSource

ONE, TWO, OTHER = (UUID(int=i) for i in (1, 2, 3))


class JobAnalysisDetailsTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        metadata = MetaData()
        postings = Table("job_postings", metadata, Column("id", Uuid, primary_key=True))
        tables = {}
        extras = {
            "locations": [],
            "responsibilities": [],
            "qualifications": [Column("level", String), Column("categories", JSON)],
            "conditions": [Column("type", String)],
            "compensation": [Column("type", String), Column("minimum", Numeric), Column("maximum", Numeric),
                             Column("currency", String), Column("interval", String), Column("applies_to", String)],
        }
        for name, fields in extras.items():
            tables[name] = Table("job_analysis_" + name, metadata,
                                 Column("job_posting_id", Uuid), Column("position", Integer),
                                 Column("value", String), *fields)
        metadata.create_all(engine)
        with engine.begin() as con:
            con.execute(postings.insert(), [{"id": job} for job in (ONE, TWO, OTHER)])
            con.execute(tables["responsibilities"].insert(), [
                {"job_posting_id": ONE, "position": i, "value": f"Work item {i}"} for i in reversed(range(12))
            ] + [{"job_posting_id": TWO, "position": 8, "value": "Build a dashboard."},
                 {"job_posting_id": OTHER, "position": 1, "value": "From another posting."}])
            con.execute(tables["qualifications"].insert(), [
                {"job_posting_id": ONE, "position": 0, "value": "SQL or Python required",
                 "level": "required", "categories": ["skill"]},
                {"job_posting_id": ONE, "position": 1, "value": "Experience writing SQL", "level": "required",
                 "categories": ["skill", "experience"]},
                {"job_posting_id": TWO, "position": 0, "value": "NoSQL", "level": "required", "categories": ["skill"]},
                {"job_posting_id": TWO, "position": 1, "value": "SQL and C++", "level": "preferred",
                 "categories": ["skill"]}])
            con.execute(tables["locations"].insert(), [{"job_posting_id": ONE, "position": 0, "value": "Boston, MA"}])
            con.execute(tables["conditions"].insert(), [
                {"job_posting_id": TWO, "position": 0, "type": "schedule", "value": "Day shifts. " * 100}])
            con.execute(tables["compensation"].insert(), [
                {"job_posting_id": ONE, "position": 0, "value": "Hourly pay starts at $21.75.",
                 "type": "hourly_rate", "minimum": Decimal("21.75"), "maximum": None,
                 "currency": "USD", "interval": "hour", "applies_to": "summer interns"}])
        self.reader = ReadOnlyDatabaseSource(sessionmaker(engine))

    def test_comparison_retains_each_postings_order_scope_units_and_omissions(self):
        with self.reader._session() as session:
            details = load_analysis_details(session, [ONE, TWO])
        self.assertEqual(set(details), {ONE, TWO})
        first, second = details[ONE], details[TWO]
        responsibilities = first["responsibilities"]
        self.assertEqual([r["value"] for r in responsibilities], [f"Work item {i}" for i in range(len(responsibilities))])
        self.assertGreater(first["omitted_items"]["responsibilities"], 0)
        self.assertEqual(first["omitted_items"]["responsibilities"] + len(responsibilities), 12)
        self.assertEqual(second["responsibilities"], [{"value": "Build a dashboard."}])
        self.assertEqual(first["locations"], [{"value": "Boston, MA"}])
        self.assertEqual(second["locations"], [])
        self.assertEqual([r["categories"] for r in first["qualifications"]], [["skill"], ["skill", "experience"]])
        self.assertEqual((first["qualifications"][0]["value"], first["qualifications"][0]["level"]),
                         ("SQL or Python required", "required"))
        pay, = first["compensation"]
        self.assertEqual((Decimal(pay["minimum"]), pay["maximum"], pay["currency"], pay["interval"], pay["applies_to"]),
                         (Decimal("21.75"), None, "USD", "hour", "summer interns"))
        self.assertEqual(second["job_conditions"][0]["excerpted_fields"], ["value"])
        self.assertNotIn("From another posting.", json.dumps(first))
        json.dumps(list(details.values()), allow_nan=False)

    def test_literal_qualification_and_level_match_same_item_once_per_posting(self):
        def ids(term, level):
            with self.reader._session() as session:
                return set(session.scalars(select(JobPosting.id).where(qualification_exists(term, level))))

        self.assertEqual(ids("sql", "required"), {ONE})
        self.assertEqual(ids("SQL", "preferred"), {TWO})
        self.assertEqual(ids("C++", None), {TWO})
        self.assertEqual(ids("C", None), set())
        self.assertEqual(ids("SQL.*", None), set())
        self.assertEqual(ids(None, "required"), {ONE, TWO})


if __name__ == "__main__":
    unittest.main()
