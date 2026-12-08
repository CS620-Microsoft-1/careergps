"""Resource catalog filtering, the saved plan API and the overall match summary. No DB or network:
the plan storage functions are replaced with FakePlans (tests/test_plans_postgres.py covers the table)."""
from datetime import UTC, datetime
import unittest
from unittest.mock import MagicMock, patch
import uuid

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import deps
from app.core.security import SupabaseTokenVerifier
from app.main import app
from types import SimpleNamespace

from app.services import plans
from app.schemas.certifications import Certification
from app.services.copilot.online_courses import lookup_online_course
from app.services.resources import (
    _certification, certification_cost, family_skills, load_catalog, resources_for, school_details,
)
from app.services.skill_gaps.match import summarize_match
from tests.support import SUPABASE_URL, FakeJwks, make_token, new_signing_key
from tests.test_me import FakeAccountService, onboarding_body


class ResourceCatalogTests(unittest.TestCase):
    def test_every_catalog_skill_has_a_resource_for_every_school(self) -> None:
        for family in ("software_engineer", "data_analyst", "ai_engineer"):
            for school in ("University of Wisconsin–Madison", "Another University"):
                covered = {skill for entry in resources_for(family, school) for skill in entry["skills"]}
                self.assertEqual(set(), family_skills(family) - covered, (family, school))

    def test_resources_close_only_the_roles_skills(self) -> None:
        skills = family_skills("data_analyst")
        for entry in resources_for("data_analyst", None):
            self.assertTrue(entry["skills"])
            self.assertTrue(set(entry["skills"]) <= skills, entry["id"])

    def test_school_resources_need_a_matching_school(self) -> None:
        def ids(school):
            return {entry["id"] for entry in resources_for("data_analyst", school)}
        self.assertIn("uw-cs-564", ids("University of Wisconsin-Madison"))
        self.assertIn("uw-cs-564", ids("UW–Madison"))
        self.assertNotIn("uw-cs-564", ids("Purdue University"))
        self.assertNotIn("uw-cs-564", ids(None))

    def test_certifications_come_from_the_certification_catalog(self) -> None:
        self.assertFalse([entry["id"] for entry in load_catalog() if entry["type"] == "certification"])
        practitioner = {entry["id"]: entry for entry in resources_for("software_engineer", None)}["aws-cloud-practitioner"]
        self.assertEqual("certification", practitioner["type"])
        self.assertEqual(["cloud"], practitioner["skills"])
        self.assertNotIn("aws-cloud-practitioner", {entry["id"] for entry in resources_for("data_analyst", None)})
        for family in ("software_engineer", "data_analyst", "ai_engineer"):
            family_ids = [entry["id"] for entry in resources_for(family, None)]
            self.assertEqual(len(family_ids), len(set(family_ids)), family)

    def test_certification_cost_text(self) -> None:
        def meta(cost_usd: float | None) -> str:
            item = Certification(id="c", name="C", provider="P", url="https://example.com", cost_usd=cost_usd,
                                 cost_note="Included with Coursera Plus", level="beginner",
                                 skills={"data_analyst": ["sql"]}, last_verified="2026-11-01")
            return _certification(item, "data_analyst")["meta"]

        self.assertEqual("Beginner · Included with Coursera Plus", meta(None))
        self.assertEqual("Beginner · Free", meta(0))
        self.assertEqual("Beginner · $150 · Included with Coursera Plus", meta(150))

    def test_catalog_skill_ids_exist(self) -> None:
        known = family_skills("software_engineer") | family_skills("data_analyst") | family_skills("ai_engineer")
        for entry in load_catalog():
            self.assertTrue(set(entry["skills"]) <= known, entry["id"])


class CopilotOnlineCourseLookupTests(unittest.TestCase):
    def test_kaggle_pandas_by_title_or_provider_and_title_matches_resources(self):
        listed = next(entry for entry in load_catalog() if entry["id"] == "kaggle-pandas")
        for query in ("Pandas", "Kaggle Learn Pandas", " kaggle   learn — PANDAS "):
            with self.subTest(query=query):
                course = lookup_online_course(query)
                self.assertEqual(course, listed)
                self.assertEqual(course["type"], "online_course")
                course["skills"].clear()
                self.assertTrue(listed["skills"])

    def test_duplicate_titles_require_provider_and_return_only_public_fields(self):
        first = {"id": "a", "type": "online_course", "title": "Intro", "provider": "A",
                 "meta": "Self-paced", "description": "Practice", "skills": ["python"], "private_note": "internal"}
        second = {**first, "id": "b", "provider": "B"}
        with patch("app.services.resources.load_catalog", return_value=(first, second)):
            with self.assertRaises(HTTPException) as ambiguous:
                lookup_online_course("Intro")
            self.assertEqual(ambiguous.exception.status_code, 409)
            self.assertIn("A — Intro", ambiguous.exception.detail)
            self.assertIn("B — Intro", ambiguous.exception.detail)
            course = lookup_online_course("B Intro")
            self.assertEqual(course, {k: v for k, v in second.items() if k != "private_note"})
            self.assertNotIn("cost", course)
            self.assertNotIn("time", course)

    def test_unknown_and_non_public_courses_are_distinct_from_catalog_failure(self):
        for entry in ({"id": "a", "type": "school_course", "title": "Intro"},
                      {"id": "b", "type": "online_course", "school": "Example University", "title": "Intro"}):
            with self.subTest(entry=entry), patch("app.services.resources.load_catalog", return_value=(entry,)):
                self.assertIsNone(lookup_online_course("Intro"))
        self.assertIsNone(lookup_online_course("course that is not listed"))
        with patch("app.services.resources.load_catalog", side_effect=FileNotFoundError()):
            with self.assertRaises(HTTPException) as unavailable:
                lookup_online_course("Pandas")
            self.assertEqual(unavailable.exception.status_code, 503)


class CardDetailsTests(unittest.TestCase):
    """time · cost · level for the suggested-plan cards (review on PR #58)."""

    def test_every_online_course_has_a_cost(self) -> None:
        for entry in load_catalog():
            if entry["type"] == "online_course":
                self.assertTrue(entry.get("cost"), entry["id"])

    def test_each_type_gets_its_details(self) -> None:
        by_type = {}
        for entry in resources_for("data_analyst", "University of Wisconsin–Madison"):
            by_type.setdefault(entry["type"], entry)
        project, certification = by_type["project"], by_type["certification"]
        self.assertRegex(project["time"], r"^\d+ h$")
        self.assertIn(project["level"], {"Beginner", "Intermediate", "Advanced"})
        self.assertNotIn("time", certification)
        self.assertTrue(certification["cost"] and certification["level"])
        self.assertTrue(by_type["online_course"]["cost"])

    def test_certification_costs_are_short(self) -> None:
        def cost(usd, note):
            return certification_cost(SimpleNamespace(cost_usd=usd, cost_note=note))
        self.assertEqual("Free", cost(0, "Free"))
        self.assertEqual("$150 exam", cost(150, "Exam fee"))
        self.assertEqual("$59/mo with Coursera Plus", cost(59, "Coursera Plus subscription, per month"))
        self.assertEqual("$404 voucher", cost(404, "Exam voucher"))
        self.assertEqual("Included with a subscription", cost(None, "Included with a subscription"))

    def test_database_rows_get_time_and_cost_from_what_they_store(self) -> None:
        def org(meta):
            return school_details({"type": "student_org", "meta": meta})
        self.assertEqual({"time": "Weekly coding meetups", "cost": "Free"}, org("Weekly coding meetups · free"))
        self.assertEqual({"time": "Each semester", "cost": "$20 dues"}, org("Each semester · $20 dues"))
        # Any other shape is kept whole as its time, so nothing is lost.
        self.assertEqual({"time": "Weekly"}, org("Weekly"))
        self.assertEqual({"time": "Fridays · in person"}, org("Fridays · in person"))
        self.assertEqual({}, org(""))
        course = {"type": "school_course", "meta": "Check the course guide for terms"}
        self.assertEqual({"time": "3 credits"}, school_details({**course, "credits": "3"}))
        self.assertEqual({"time": "1 credit"}, school_details({**course, "credits": "1"}))
        self.assertEqual({}, school_details(course))


def _skill(strength, required, preferred=0, n=100):
    return {"resume_evidence_strength": strength,
            "demand": {"N": n, "required_job_count": required, "preferred_only_job_count": preferred}}


class MatchSummaryTests(unittest.TestCase):
    def test_weights_evidence_by_demand_and_skips_unscored_skills(self) -> None:
        report = {"skills": [_skill(1.0, 60), _skill(0.0, 20), _skill(None, 90), _skill(0.5, 0)]}
        match = summarize_match(report)
        self.assertEqual(0.75, match["score"])
        self.assertEqual(2, match["scored_skill_count"])
        self.assertEqual(1, match["unscored_skill_count"])

    def test_no_report_or_no_demand_has_no_match(self) -> None:
        self.assertIsNone(summarize_match(None))
        self.assertIsNone(summarize_match({"skills": [_skill(None, 10), _skill(1.0, 0)]}))


class FakePlans:
    """In-memory stand-in for the app.services.plans functions, with the same status rules."""

    def __init__(self) -> None:
        self.rows: dict[tuple, dict] = {}

    def items(self, session, user_id, family):
        return [dict(item) for (owner, item_family, _), item in self.rows.items() if (owner, item_family) == (user_id, family)]

    def set_status(self, session, user_id, family, resource_id, status):
        now = datetime.now(UTC).isoformat()
        item = self.rows.setdefault((user_id, family, resource_id), {"resource_id": resource_id, "saved_at": now,
                                                                     "done_at": None, "position": None})
        item["status"] = status
        item["done_at"] = (item["done_at"] or now) if status == "done" else None
        return dict(item)

    def save_suggested(self, session, user_id, family, steps, alongside):
        self.apply_order(session, user_id, family, steps, alongside)
        return self.items(session, user_id, family)

    def apply_order(self, session, user_id, family, steps, alongside):
        now = datetime.now(UTC).isoformat()
        for (owner, item_family, _), item in self.rows.items():
            if (owner, item_family) == (user_id, family):
                item["position"] = None
        for resource_id in [*steps, *alongside]:
            self.rows.setdefault((user_id, family, resource_id), {"resource_id": resource_id, "status": "saved",
                                                                  "saved_at": now, "done_at": None, "position": None})
        for index, resource_id in enumerate(steps, start=1):
            self.rows[(user_id, family, resource_id)]["position"] = index

    def remove(self, session, user_id, family, resource_id):
        self.rows.pop((user_id, family, resource_id), None)

    def install(self, test: unittest.TestCase) -> None:
        for name in ("items", "set_status", "save_suggested", "apply_order", "remove"):
            patcher = patch.object(plans, name, getattr(self, name))
            patcher.start()
            test.addCleanup(patcher.stop)


class PlanApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = FakePlans()
        self.store.install(self)
        key = new_signing_key()
        verifier = SupabaseTokenVerifier(SUPABASE_URL, jwks_client=FakeJwks(key))
        self.accounts = FakeAccountService()
        app.dependency_overrides[deps.get_account_service] = lambda: self.accounts
        app.dependency_overrides[deps.get_token_verifier] = lambda: verifier
        app.dependency_overrides[deps.get_db] = lambda: MagicMock()
        self.client = TestClient(app)
        self.user_id = uuid.uuid4()
        self.headers = {"Authorization": f"Bearer {make_token(key, sub=str(self.user_id), email='ada@example.com')}"}
        self.client.post("/me", json=onboarding_body(), headers=self.headers)

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()

    def plan(self, family="data_analyst"):
        return self.client.get(f"/plan?job_family={family}", headers=self.headers).json()["items"]

    def test_resources_need_onboarding(self) -> None:
        self.assertEqual(401, self.client.get("/resources?job_family=data_analyst").status_code)
        self.accounts.users.clear()
        self.assertEqual(403, self.client.get("/resources?job_family=data_analyst", headers=self.headers).status_code)

    def test_resources_follow_the_accounts_school(self) -> None:
        listed = self.client.get("/resources?job_family=data_analyst", headers=self.headers).json()
        self.assertIn("uw-cs-564", [entry["id"] for entry in listed["resources"]])

    def test_save_mark_done_and_remove(self) -> None:
        saved = self.client.put("/plan/items/mode-sql-tutorial", json={"job_family": "data_analyst"}, headers=self.headers)
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual([("mode-sql-tutorial", "saved")], [(i["resource_id"], i["status"]) for i in self.plan()])
        self.assertEqual([], self.plan("software_engineer"))

        done = self.client.put("/plan/items/mode-sql-tutorial", json={"job_family": "data_analyst", "status": "done"},
                               headers=self.headers).json()
        self.assertEqual("done", done["status"])
        self.assertIsNotNone(done["done_at"])
        self.assertEqual(saved.json()["saved_at"], done["saved_at"])

        removed = self.client.delete("/plan/items/mode-sql-tutorial?job_family=data_analyst", headers=self.headers)
        self.assertEqual(204, removed.status_code)
        self.assertEqual([], self.plan())

    def test_rejects_unknown_or_other_role_resources(self) -> None:
        for resource_id in ("not-a-resource", "neetcode-150"):
            response = self.client.put(f"/plan/items/{resource_id}", json={"job_family": "data_analyst"},
                                       headers=self.headers)
            self.assertEqual(404, response.status_code, resource_id)
        self.assertEqual(422, self.client.put("/plan/items/sqlbolt", json={"job_family": "data_analyst",
                                              "status": "archived"}, headers=self.headers).status_code)

    def test_add_a_suggested_plan(self) -> None:
        self.client.put("/plan/items/sqlbolt", json={"job_family": "data_analyst"}, headers=self.headers)
        body = {"job_family": "data_analyst", "steps": ["uw-cs-564", "mode-sql-tutorial"], "alongside": []}
        response = self.client.put("/plan/suggested", json=body, headers=self.headers)
        self.assertEqual(200, response.status_code, response.text)
        positions = {i["resource_id"]: i["position"] for i in response.json()["items"]}
        self.assertEqual({"uw-cs-564": 1, "mode-sql-tutorial": 2, "sqlbolt": None}, positions)
        self.assertEqual(positions, {i["resource_id"]: i["position"] for i in self.plan()})

    def test_a_suggested_plan_with_an_unknown_resource_saves_nothing(self) -> None:
        body = {"job_family": "data_analyst", "steps": ["sqlbolt", "neetcode-150"]}
        self.assertEqual(404, self.client.put("/plan/suggested", json=body, headers=self.headers).status_code)
        self.assertEqual([], self.plan())

    def test_a_single_save_rejects_a_position(self) -> None:
        response = self.client.put("/plan/items/sqlbolt", json={"job_family": "data_analyst", "position": 1},
                                   headers=self.headers)
        self.assertEqual(422, response.status_code)

    def test_plans_are_per_student(self) -> None:
        self.client.put("/plan/items/sqlbolt", json={"job_family": "data_analyst"}, headers=self.headers)
        self.assertEqual([], self.store.items(None, uuid.uuid4(), "data_analyst"))


if __name__ == "__main__":
    unittest.main()
