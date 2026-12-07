"""Public catalog questions use complete filtered collections and bounded evidence."""
import unittest
from unittest.mock import patch

from app.schemas.copilot import PublicCatalogQuery
from app.services.catalog_store import CatalogUnavailable
from app.services.copilot.catalog_query import query_catalog


def ask(operation, **filters):
    arguments = dict(operation=operation, types=[], school=None, provider=None, skill=None,
                     role=None, level=None, cost=None, max_hours=None, credits=None, query=None,
                     group_by=None, items=[], offset=0, limit=5)
    return query_catalog(PublicCatalogQuery.model_validate({**arguments, **filters}))


def course(identifier, title, **fields):
    return {"id": identifier, "title": title, "type": "school_course", "school": "University of Wisconsin–Madison",
            "provider": "Campus catalog", "skills": ["relational_sql"], **fields}


class CatalogCollectionTests(unittest.TestCase):
    def source(self, rows):
        mock = patch("app.services.copilot.catalog_query.load_records",
                     return_value=(rows, {"school_course": "database"}))
        return self.enterContext(mock)

    def test_count_all_pagination_and_grouping_use_same_unique_filtered_set(self):
        alpha = course("alpha", "Alpha", credits="1–4")
        beta = course("beta", "Beta", credits="3")
        source = self.source([beta, alpha, beta.copy(), course("missing", "Unknown credits"),
                              course("other", "Another school", school="UW–Milwaukee"),
                              course("nosql", "NoSQL", skills=["nosql_search"])])
        filters = dict(types=["school_course"], school="UW Madison", skill="SQL", credits=3, limit=1)
        count = ask("count", **filters)
        self.assertEqual(count["total"], 2)
        self.assertNotIn("records", count)
        self.assertEqual(count["provenance"], {"school_course": "database"})
        source.assert_called_once_with({"school_course"})

        page = ask("list", **filters)
        self.assertEqual((page["total"], page["records"][0]["id"], page["next_offset"]), (2, "alpha", 1))
        page = ask("list", offset=1, **filters)
        self.assertEqual(page["records"][0]["id"], "beta")
        self.assertIsNone(page["next_offset"])
        grouped = ask("group", group_by="provider", **filters)
        self.assertEqual(grouped["groups"], [{"value": "Campus catalog", "count": 2}])

    def test_role_mapped_skills_and_ambiguous_names(self):
        common = dict(type="certification", title="Fundamentals", skills=["sql", "cloud"],
                      roles=["data_analyst", "software_engineer"],
                      skills_by_role={"software_engineer": ["cloud"], "data_analyst": ["sql"]})
        self.source([dict(common, id="one", provider="A"), dict(common, id="two", provider="B")])
        self.assertEqual(ask("count", skill="sql", role="software_engineer")["total"], 0)
        self.assertEqual(ask("count", skill="sql", role="data_analyst")["total"], 2)
        compared = ask("compare", items=["Fundamentals", "B Fundamentals", "absent"])
        self.assertEqual(compared["total"], 2)
        ambiguous, matched, absent = compared["comparisons"]
        self.assertEqual([row["provider"] for row in ambiguous["candidates"]], ["A", "B"])
        self.assertEqual((matched["status"], matched["record"]["id"]), ("matched", "two"))
        self.assertEqual(absent["status"], "not_found")

    def test_free_audit_and_unknown_time_do_not_satisfy_free_hour_filters(self):
        online = dict(type="online_course", provider="Demo", skills=["python"])
        self.source([dict(online, id="a", title="Clean", cost="Free", estimated_hours=2.5),
                     dict(online, id="b", title="Audit", cost="Free to audit", estimated_hours=1),
                     dict(online, id="c", title="Unknown", time="Self-paced", cost="Free"),
                     dict(online, id="d", title="Subscription", cost="Coursera Plus subscription"),
                     dict(online, id="e", title="No fee data")])
        free = ask("list", provider="demo", skill="Python", max_hours=3, cost="free")
        self.assertEqual([row["id"] for row in free["records"]], ["a"])
        self.assertEqual(ask("count", cost="free_to_audit")["total"], 1)
        self.assertEqual(ask("count", cost="paid")["total"], 1)

    def test_offline_catalog_project_deliverables_org_and_crosslisted_credits(self):
        result = ask("list", types=["project"], query="Full-Stack Task Tracker")
        self.assertIn("Database schema", result["records"][0]["deliverables"])
        result = ask("list", types=["student_org"], school="UW-Madison", query="MadHacks")
        self.assertEqual([row["title"] for row in result["records"]], ["MadHacks"])
        comparison = ask("compare", types=["school_course"], school="UW-Madison", items=["CS564", "ECE506"])
        self.assertEqual([item["record"]["credits"] for item in comparison["comparisons"]], ["4", "3"])

    def test_group_limits_apply_to_groups_and_preserve_unknown_bucket(self):
        self.source([course("1", "Alpha"), course("2", "Beta"), course("3", "Gamma", provider="")])
        result = ask("group", group_by="provider", limit=1)
        self.assertEqual((result["total"], result["group_count"], result["next_offset"]), (3, 2, 1))
        second = ask("group", group_by="provider", limit=1, offset=1)
        self.assertEqual(second["groups"], [{"value": None, "count": 1}])

    def test_group_unifies_school_aliases_and_case_variants(self):
        self.source([course("1", "Alpha", school="UW–Madison", level="Beginner", provider="Example"),
                     course("2", "Beta", level="beginner", provider="example")])
        for field in ("school", "level", "provider"):
            with self.subTest(field=field):
                result = ask("group", group_by=field)
                self.assertEqual(result["group_count"], 1)
                self.assertEqual(result["groups"][0]["count"], 2)

    def test_source_error_cannot_be_reported_as_an_empty_catalog(self):
        with patch("app.services.copilot.catalog_query.load_records", side_effect=CatalogUnavailable):
            with self.assertRaises(CatalogUnavailable):
                ask("count", types=["school_course"])


if __name__ == "__main__":
    unittest.main()
