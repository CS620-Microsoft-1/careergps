"""Choosing the weekly job analysis batch, mapping a result onto the tables, and the parallel worker.
No database: tests/test_job_analysis_results_postgres.py covers the real tables and query."""
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Lock
import time
import unittest
import uuid

from app.models import JobAnalysisCompensation, JobAnalysisQualification
from app.services.job_analysis_results import WindowPosting, analysis_rows, plan_batch
from scripts.job_posting_analysis_worker import main as worker_main, run_batch
from tests.test_job_posting_analysis_pipeline import analysis_fixture

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def posting(title="Software Engineer", company="acme", days_ago=1, key=None, **known) -> WindowPosting:
    posting_id = uuid.uuid4()
    return WindowPosting(id=posting_id, title=title, company_slug=company, first_seen_at=NOW - timedelta(days=days_ago),
                         content_hash="h1", dedup_key=key or posting_id.hex, **known)


class PlanBatchTests(unittest.TestCase):
    def test_new_focus_postings_are_chosen_and_others_ignored(self) -> None:
        new, other = posting(), posting(title="Recruiter")
        self.assertEqual([(new.id, "software_engineer")], plan_batch([new, other]).chosen)

    def test_postings_analyzed_at_their_current_text_are_not_paid_for_again(self) -> None:
        done = posting(analyzed=True, analyzed_hash="h1")
        plan = plan_batch([done])
        self.assertEqual(([], Counter({"software_engineer": 1})), (plan.chosen, plan.counts))

    def test_new_postings_come_before_refreshing_changed_ones(self) -> None:
        changed = posting(analyzed=True, analyzed_hash="old")
        new = posting()
        self.assertEqual([(new.id, "software_engineer")], plan_batch([new, changed], per_role=1).chosen)
        # Budget left over refreshes the changed posting.
        self.assertEqual([new.id, changed.id], [posting_id for posting_id, _ in plan_batch([new, changed], per_role=2).chosen])

    def test_failures_and_duplicates_wait_until_their_text_changes(self) -> None:
        excluded = posting(excluded_hash="h1")
        changed_since = posting(excluded_hash="old")
        self.assertEqual([(changed_since.id, "software_engineer")], plan_batch([excluded, changed_since]).chosen)

    def test_each_role_gets_its_budget_every_run(self) -> None:
        rows = [posting(company=f"c{index}") for index in range(5)] + [posting("Data Analyst") for _ in range(2)]
        rows.append(posting(analyzed=True, analyzed_hash="h1"))  # already analyzed: uses no budget
        plan = plan_batch(rows, per_role=3)
        self.assertEqual(Counter({"software_engineer": 3, "data_analyst": 2}),
                         Counter(family for _, family in plan.chosen))

    def test_companies_take_turns_newest_first(self) -> None:
        big = [posting(company="big", days_ago=days) for days in (1, 2, 3)]
        small = posting(company="small", days_ago=9)
        chosen = [posting_id for posting_id, _ in plan_batch([*big, small], per_role=2).chosen]
        self.assertEqual([big[0].id, small.id], chosen)

    def test_roles_alternate_so_a_cut_stays_balanced(self) -> None:
        rows = [posting("Software Engineer", company=f"s{index}") for index in range(3)]
        rows += [posting("Data Analyst", company=f"d{index}") for index in range(3)]
        families = [family for _, family in plan_batch(rows).chosen]
        self.assertEqual(["data_analyst", "software_engineer"] * 3, families)

    def test_same_title_and_description_is_analyzed_once(self) -> None:
        done = posting(key="same", analyzed=True, analyzed_hash="h1")
        copy_of_done = posting(key="same", company="other")
        first, second = posting(key="pair", days_ago=1), posting(key="pair", days_ago=2)
        plan = plan_batch([done, copy_of_done, first, second])
        self.assertEqual([(first.id, "software_engineer")], plan.chosen)
        self.assertEqual({(copy_of_done.id, done.id), (second.id, first.id)},
                         {(row.id, holder) for row, holder in plan.duplicates})

    def test_duplicates_are_found_even_when_the_budget_is_spent(self) -> None:
        done = posting(key="same", analyzed=True, analyzed_hash="h1")
        copy = posting(key="same", days_ago=2)
        newest = posting(days_ago=0)  # takes the only slot
        plan = plan_batch([done, copy, newest], per_role=1)
        self.assertEqual([(newest.id, "software_engineer")], plan.chosen)
        self.assertEqual([(copy.id, done.id)], [(row.id, holder) for row, holder in plan.duplicates])


class AnalysisRowsTests(unittest.TestCase):
    def test_maps_every_list_in_order_with_its_extra_fields(self) -> None:
        data = analysis_fixture(uuid.uuid4(), include_overview=True)
        data["compensation"][0]["minimum"] = 100000.5
        parent, children = analysis_rows(data)
        self.assertEqual(data["role_overview"]["value"], parent["role_overview"])
        self.assertEqual(data["role_overview"]["evidence"], parent["role_overview_evidence"])
        self.assertEqual({"job_family", "seniority", "role_overview", "role_overview_evidence", "benefits",
                          "other_relevant_information"}, set(parent))
        expected = sum(len(data[name]) for name in
                       ("locations", "responsibilities", "qualifications", "job_conditions", "compensation"))
        self.assertEqual(expected, len(children))
        [(_, qualification)] = [(model, values) for model, values in children if model is JobAnalysisQualification]
        self.assertEqual({"position": 0, "value": "Must have Python or Go.", "level": "required",
                          "categories": ["skill"], "evidence": data["qualifications"][0]["evidence"]}, qualification)
        [(_, pay)] = [(model, values) for model, values in children if model is JobAnalysisCompensation]
        self.assertEqual((Decimal("100000.5"), Decimal("120000"), "year"), (pay["minimum"], pay["maximum"], pay["interval"]))


class FakePipeline:
    def __init__(self, outcome) -> None:
        self.outcome = outcome
        self.calls: list[str] = []
        self.running = self.peak = 0
        self.lock = Lock()

    def analyze(self, job_posting_id, *, focused_only=False):
        with self.lock:
            self.calls.append(job_posting_id)
            self.running += 1
            self.peak = max(self.peak, self.running)
        time.sleep(0.02)
        with self.lock:
            self.running -= 1
        return self.outcome(job_posting_id)


class RunBatchTests(unittest.TestCase):
    def test_analyzes_each_posting_once_up_to_concurrency_at_a_time(self) -> None:
        pipeline = FakePipeline(lambda job_id: {"status": "succeeded"})
        ids = [str(uuid.uuid4()) for _ in range(9)]
        counts = run_batch(pipeline, ids, concurrency=3)
        self.assertEqual(Counter({"succeeded": 9}), counts)
        self.assertEqual(sorted(ids), sorted(pipeline.calls))
        self.assertEqual(3, pipeline.peak)

    def test_one_error_does_not_stop_the_batch(self) -> None:
        def outcome(job_id):
            if job_id == "boom":
                raise RuntimeError("lost lease")
            return {"status": "failed" if job_id == "bad" else "succeeded"}
        counts = run_batch(FakePipeline(outcome), ["boom", "bad", "ok"], concurrency=2)
        self.assertEqual(Counter({"error": 1, "failed": 1, "succeeded": 1}), counts)

    def test_rejects_a_non_positive_concurrency(self) -> None:
        with self.assertRaises(ValueError):
            run_batch(FakePipeline(lambda job_id: {}), [], concurrency=0)

    def test_sample_options_need_sample_mode(self) -> None:
        with self.assertRaises(SystemExit):
            worker_main(["--concurrency", "4"])


if __name__ == "__main__":
    unittest.main()
