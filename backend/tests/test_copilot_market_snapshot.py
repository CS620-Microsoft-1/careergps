"""The public market tool reports comparable counts from the same snapshot as Destinations."""
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.schemas.copilot_jobs import MarketSnapshotQuery
from app.services.copilot.market_snapshot import query_market_snapshot
from app.services.skill_gaps import market


def query(*, roles=(), skills=(), metric="demand", limit=8, offset=0):
    return query_market_snapshot(MarketSnapshotQuery(
        roles=list(roles), skills=list(skills), metric=metric, limit=limit, offset=offset))


class MarketSnapshotTests(unittest.TestCase):
    def test_sql_comparison_retains_role_taxonomy_and_denominators(self):
        result = query(skills=["SQL"])
        by_role = {role["role"]: role for role in result["roles"]}
        ai = by_role["ai_engineer"]
        data = by_role["data_analyst"]
        swe = by_role["software_engineer"]
        self.assertEqual((ai["skills"][0]["numerator"], ai["sample_size"], ai["skills"][0]["percent"]),
                         (73, 566, 12.90))
        self.assertEqual((data["skills"][0]["numerator"], data["sample_size"], data["skills"][0]["percent"]),
                         (113, 174, 64.94))
        self.assertEqual((swe["skills"][0]["skill_id"], swe["skills"][0]["skill_name"]),
                         ("relational_sql", "SQL & relational databases"))
        self.assertIsNone(result["posting_window"])
        self.assertTrue(result["snapshot_generated_at"].startswith("2026-10-24"))
        self.assertTrue(result["coverage_limitations"])
        self.assertEqual(result["numerator_definition"], "required + preferred_only")

    def test_untracked_is_distinct_from_recorded_zero_and_ml_matches_exact_concept(self):
        result = query(roles=["data_analyst", "ai_engineer"], skills=["ML", "spreadsheets"], metric="preferred_only")
        data, ai = result["roles"]
        self.assertEqual(data["untracked_skills"], ["ML"])
        self.assertEqual((data["skills"][0]["skill_id"], data["skills"][0]["numerator"]), ("spreadsheets", 0))
        self.assertEqual(ai["untracked_skills"], ["spreadsheets"])
        self.assertEqual([item["skill_id"] for item in ai["skills"]], ["machine_learning"])
        self.assertGreater(ai["skills"][0]["rank_in_role"], 0)
        only_untracked = query(roles=["ai_engineer"], skills=["untracked sample"])["roles"][0]
        self.assertEqual(only_untracked["skills"], [])
        self.assertEqual(only_untracked["untracked_skills"], ["untracked sample"])

    def test_each_metric_uses_its_named_count(self):
        for metric, count in (("required", 110), ("preferred_only", 3), ("unspecified", 15)):
            with self.subTest(metric=metric):
                row = query(roles=["data_analyst"], skills=["sql"], metric=metric)["roles"][0]["skills"][0]
                self.assertEqual(row["numerator"], count)
                self.assertEqual(row["percent"], round(100 * count / 174, 2))

    def test_rank_and_pagination_are_stable_within_role(self):
        full = query(roles=["ai_engineer"], limit=25)["roles"][0]
        first = query(roles=["ai_engineer"], limit=2)["roles"][0]
        next_page = query(roles=["ai_engineer"], limit=2, offset=first["next_offset"])["roles"][0]
        self.assertEqual(first["matched_skill_count"], full["tracked_skill_count"])
        self.assertEqual(first["skills"] + next_page["skills"], full["skills"][:4])
        self.assertEqual([row["rank_in_role"] for row in next_page["skills"]], [3, 4])
        self.assertEqual(sorted(full["skills"], key=lambda row: (-row["numerator"], row["skill_id"])), full["skills"])
        self.assertIsNone(full["next_offset"])
        selected = query(roles=["ai_engineer"], skills=[next_page["skills"][1]["skill_id"]])["roles"][0]
        self.assertEqual(selected["skills"][0]["rank_in_role"], 4)

    def test_demand_ranking_matches_destinations_for_tied_posting_counts(self):
        data = market.get_market_demand("data_analyst")
        page_order = sorted(data["skills"], key=lambda row: (
            -(row["required_ratio"] + row["preferred_only_ratio"]), row["skill_id"]))
        result = query(roles=["data_analyst"], limit=8)["roles"][0]["skills"]
        self.assertEqual([row["skill_id"] for row in result], [row["skill_id"] for row in page_order[:8]])

    def test_unavailable_snapshot_never_becomes_zero_demand(self):
        inconsistent = market.get_market_demand("data_analyst")
        inconsistent["skills"][0]["N"] += 1
        for kwargs in ({"side_effect": FileNotFoundError("missing")}, {"return_value": inconsistent}):
            with self.subTest(kwargs=list(kwargs)), patch.object(market, "get_market_demand", **kwargs):
                with self.assertRaises(HTTPException) as caught:
                    query(roles=["data_analyst"])
                self.assertEqual(caught.exception.status_code, 503)
