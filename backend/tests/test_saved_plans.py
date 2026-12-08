"""Saved action plans: the progress rules, the request checks and the API. No DB or network: storage is
replaced with in-memory fakes (tests/test_plans_postgres.py covers the tables)."""
from datetime import UTC, datetime
import unittest
from unittest.mock import MagicMock, patch
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import deps
from app.core.security import SupabaseTokenVerifier
from app.main import app
from app.schemas.saved_plans import SavedPlanCreate
from app.services import saved_plans
from app.services.resources import resources_for
from tests.support import SUPABASE_URL, FakeJwks, make_token, new_signing_key
from tests.test_me import FakeAccountService, onboarding_body
from tests.test_resources_and_plan import FakePlans

RUN_ID = str(uuid.uuid4())


def plan_body(**changes) -> dict:
    """A Data Analyst plan made of real catalog resources (UW–Madison)."""
    body = {
        "job_family": "data_analyst",
        "title": "SQL first, then dashboards",
        "summary": "SQL is your biggest gap, so it comes first.",
        "mode": "full",
        "skill_ids": ["sql", "data_modeling", "data_analysis"],
        "source": "agent",
        "skill_gap_run_id": RUN_ID,
        "steps": [
            {"resource_id": "sqlbolt", "skill_ids": ["sql"], "reason": "Learn the SQL basics first."},
            {"resource_id": "uw-cs-564", "skill_ids": ["sql", "data_modeling"], "reason": "Model real data."},
        ],
        "alongside": [{"resource_id": "uw-data-science-hub", "skill_ids": ["data_analysis"], "reason": ""}],
    }
    return {**body, **changes}


class ProgressTests(unittest.TestCase):
    saved_plan = {"steps": [{"resource_id": "a"}, {"resource_id": "b"}, {"resource_id": "c"}],
                  "alongside": [{"resource_id": "club"}]}
    available = {"a", "b", "c", "club"}

    def test_status_follows_the_done_steps(self) -> None:
        cases = [(set(), (0, 4, 0, "not_started")),
                 ({"a"}, (1, 4, 25, "in_progress")),
                 ({"a", "b", "c"}, (3, 4, 75, "in_progress")),
                 ({"a", "b", "c", "club"}, (4, 4, 100, "completed"))]
        for done, expected in cases:
            with self.subTest(done=done):
                result = saved_plans.progress(self.saved_plan, done, self.available)
                self.assertEqual(expected, (result["done"], result["total"], result["percent"], result["status"]))

    def test_done_resources_outside_the_plan_do_not_count(self) -> None:
        self.assertEqual(0, saved_plans.progress(self.saved_plan, {"other"}, self.available)["done"])

    def test_resources_that_left_the_catalog_are_not_counted(self) -> None:
        result = saved_plans.progress(self.saved_plan, {"a", "b"}, {"a", "b"})
        self.assertEqual((2, 2, 100, "completed"), (result["done"], result["total"], result["percent"], result["status"]))

    def test_a_plan_with_nothing_left_is_not_started(self) -> None:
        result = saved_plans.progress(self.saved_plan, set(), set())
        self.assertEqual((0, 0, 0, "not_started"), (result["done"], result["total"], result["percent"], result["status"]))

    def test_percent_is_rounded(self) -> None:
        self.assertEqual(33, saved_plans.progress({"steps": self.saved_plan["steps"], "alongside": []},
                                                  {"a"}, self.available)["percent"])


class RequestTests(unittest.TestCase):
    def test_a_valid_plan_is_trimmed(self) -> None:
        data = SavedPlanCreate.model_validate(plan_body(title="  SQL first  "))
        self.assertEqual("SQL first", data.title)

    def test_rejects_inconsistent_plans(self) -> None:
        cases = {
            "blank title": {"title": "   "},
            "no steps": {"steps": []},
            "no gaps": {"skill_ids": []},
            "repeated gap": {"skill_ids": ["sql", "sql"]},
            "unknown mode": {"mode": "fastest"},
            "unknown source": {"source": "user"},
            "not a run id": {"skill_gap_run_id": "run-1"},
            "repeated resource": {"alongside": [{"resource_id": "sqlbolt", "skill_ids": ["sql"]}]},
            "step closes another gap": {"steps": [{"resource_id": "sqlbolt", "skill_ids": ["python"]}]},
            "step closes nothing": {"steps": [{"resource_id": "sqlbolt", "skill_ids": []}]},
            "long reason": {"steps": [{"resource_id": "sqlbolt", "skill_ids": ["sql"], "reason": "x" * 501}]},
            "extra field": {"status": "completed"},
        }
        for name, changes in cases.items():
            with self.subTest(name), self.assertRaises(ValidationError):
                SavedPlanCreate.model_validate(plan_body(**changes))


class FakeSavedPlans:
    """In-memory stand-in for the app.services.saved_plans storage functions, with the same rules.
    follow adds resources to the FakePlans store, as the real one adds them to plan_items; create doesn't."""

    def __init__(self, plan_store: FakePlans) -> None:
        self.plan_store = plan_store
        self.rows: dict[uuid.UUID, tuple[uuid.UUID, dict]] = {}

    @staticmethod
    def _ids(items):
        return [item["resource_id"] for item in items]

    def create(self, session, user_id, data):
        saved_plan = {**data, "id": uuid.uuid4(), "saved_at": datetime.now(UTC).isoformat(), "archived_at": None}
        self.rows[saved_plan["id"]] = (user_id, saved_plan)
        return dict(saved_plan)

    def list_for(self, session, user_id, family):
        mine = [saved_plan for owner, saved_plan in self.rows.values()
                if owner == user_id and saved_plan["job_family"] == family]
        return [dict(saved_plan) for saved_plan in sorted(mine, key=lambda p: p["saved_at"], reverse=True)]

    def get(self, session, user_id, plan_id):
        owner, saved_plan = self.rows.get(plan_id, (None, None))
        return dict(saved_plan) if owner == user_id else None

    def set_archived(self, session, user_id, plan_id, archived):
        if self.get(session, user_id, plan_id) is None:
            return None
        saved_plan = self.rows[plan_id][1]
        if archived and saved_plan["archived_at"] is None:
            saved_plan["archived_at"] = datetime.now(UTC).isoformat()
        elif not archived:
            saved_plan["archived_at"] = None
        return dict(saved_plan)

    def follow(self, session, user_id, plan_id, available):
        saved_plan = self.get(session, user_id, plan_id)
        if saved_plan is None:
            return None
        steps = [i for i in self._ids(saved_plan["steps"]) if i in available]
        if not steps:
            raise saved_plans.NothingToFollow("None of this plan's steps is available any more")
        self.plan_store.apply_order(session, user_id, saved_plan["job_family"], steps,
                                    [i for i in self._ids(saved_plan["alongside"]) if i in available])
        return saved_plan

    def remove(self, session, user_id, plan_id):
        if self.get(session, user_id, plan_id) is None:
            return False
        del self.rows[plan_id]
        return True

    def install(self, test: unittest.TestCase) -> None:
        for name in ("create", "list_for", "get", "set_archived", "follow", "remove"):
            patcher = patch.object(saved_plans, name, getattr(self, name))
            patcher.start()
            test.addCleanup(patcher.stop)


class SavedPlanApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan_store = FakePlans()
        self.plan_store.install(self)
        self.store = FakeSavedPlans(self.plan_store)
        self.store.install(self)
        # Marking a school course done also records it as taken (covered in tests/test_student_courses.py).
        patcher = patch("app.api.routes.resources.record_done_course")
        patcher.start()
        self.addCleanup(patcher.stop)
        key = new_signing_key()
        verifier = SupabaseTokenVerifier(SUPABASE_URL, jwks_client=FakeJwks(key))
        self.accounts = FakeAccountService()
        app.dependency_overrides[deps.get_account_service] = lambda: self.accounts
        app.dependency_overrides[deps.get_token_verifier] = lambda: verifier
        app.dependency_overrides[deps.get_db] = lambda: MagicMock()
        self.client = TestClient(app)
        self.key = key
        self.headers = self.sign_up()

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()

    def sign_up(self) -> dict:
        user_id = uuid.uuid4()
        headers = {"Authorization": f"Bearer {make_token(self.key, sub=str(user_id), email=f'{user_id}@example.com')}"}
        self.client.post("/me", json=onboarding_body(), headers=headers)
        return headers

    def save(self, headers=None, **changes):
        return self.client.post("/plan/saved", json=plan_body(**changes), headers=headers or self.headers)

    def listed(self, family="data_analyst", headers=None):
        response = self.client.get(f"/plan/saved?job_family={family}", headers=headers or self.headers)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["saved_plans"]

    def mark(self, resource_id, status="done"):
        response = self.client.put(f"/plan/items/{resource_id}", json={"job_family": "data_analyst", "status": status},
                                   headers=self.headers)
        self.assertEqual(200, response.status_code, response.text)

    def test_needs_an_account(self) -> None:
        self.assertEqual(401, self.client.get("/plan/saved?job_family=data_analyst").status_code)
        self.assertEqual(401, self.client.post("/plan/saved", json=plan_body()).status_code)

    def test_saving_keeps_only_the_snapshot(self) -> None:
        response = self.save()
        self.assertEqual(201, response.status_code, response.text)
        summary = response.json()
        self.assertEqual(("SQL first, then dashboards", "full", "agent", ["sql", "data_modeling", "data_analysis"]),
                         (summary["title"], summary["mode"], summary["source"], summary["skill_ids"]))
        self.assertEqual((0, 3, 0, "not_started", None),
                         (summary["done"], summary["total"], summary["percent"], summary["status"], summary["archived_at"]))
        # The student's plan is unchanged: "Add all to my plan" or follow adds the steps.
        self.assertEqual([], self.client.get("/plan?job_family=data_analyst", headers=self.headers).json()["items"])

    def test_a_step_already_done_counts_when_the_plan_is_saved(self) -> None:
        self.mark("sqlbolt")
        summary = self.save().json()
        self.assertEqual((1, 3, "in_progress"), (summary["done"], summary["total"], summary["status"]))

    def test_progress_and_status_follow_the_done_steps(self) -> None:
        self.save()
        self.mark("sqlbolt")
        [summary] = self.listed()
        self.assertEqual((1, 3, 33, "in_progress"), (summary["done"], summary["total"], summary["percent"], summary["status"]))
        self.mark("uw-cs-564")
        self.mark("uw-data-science-hub")
        [summary] = self.listed()
        self.assertEqual((3, 100, "completed"), (summary["done"], summary["percent"], summary["status"]))
        self.mark("sqlbolt", "saved")
        self.assertEqual("in_progress", self.listed()[0]["status"])

    def test_done_counts_in_every_plan_that_has_the_resource(self) -> None:
        self.save()
        self.save(title="Just SQL", mode="selected", skill_ids=["sql"], alongside=[],
                  steps=[{"resource_id": "sqlbolt", "skill_ids": ["sql"], "reason": ""}])
        self.mark("sqlbolt")
        by_title = {summary["title"]: summary for summary in self.listed()}
        self.assertEqual((1, 3), (by_title["SQL first, then dashboards"]["done"], by_title["SQL first, then dashboards"]["total"]))
        self.assertEqual(("completed", 100), (by_title["Just SQL"]["status"], by_title["Just SQL"]["percent"]))

    def test_plans_are_listed_newest_first_per_role_and_student(self) -> None:
        self.save(title="First")
        self.save(title="Second")
        self.assertEqual(["Second", "First"], [summary["title"] for summary in self.listed()])
        self.assertEqual([], self.listed("software_engineer"))
        self.assertEqual([], self.listed(headers=self.sign_up()))

    def test_detail_has_the_steps_in_order_with_reasons_and_cards(self) -> None:
        plan_id = self.save().json()["id"]
        self.mark("sqlbolt")
        response = self.client.get(f"/plan/saved/{plan_id}", headers=self.headers)
        self.assertEqual(200, response.status_code, response.text)
        detail = response.json()
        self.assertEqual(RUN_ID, detail["skill_gap_run_id"])
        self.assertEqual([("sqlbolt", "Learn the SQL basics first.", True, "sqlbolt"),
                          ("uw-cs-564", "Model real data.", False, "uw-cs-564")],
                         [(s["resource_id"], s["reason"], s["done"], s["resource"]["id"]) for s in detail["steps"]])
        self.assertEqual("school_course", detail["steps"][1]["resource"]["type"])
        self.assertEqual(["uw-data-science-hub"], [item["resource_id"] for item in detail["alongside"]])

    def test_a_resource_that_left_the_catalog_has_no_card_and_does_not_count(self) -> None:
        plan_id = self.save().json()["id"]
        catalog = [entry for entry in resources_for("data_analyst", "University of Wisconsin–Madison")
                   if entry["id"] != "uw-cs-564"]
        with patch("app.api.routes.saved_plans.resources_for", return_value=catalog):
            detail = self.client.get(f"/plan/saved/{plan_id}", headers=self.headers).json()
            [summary] = self.listed()
        self.assertIsNone(next(s for s in detail["steps"] if s["resource_id"] == "uw-cs-564")["resource"])
        self.assertEqual(2, summary["total"])

    def test_unknown_resources_save_nothing(self) -> None:
        steps = [{"resource_id": "sqlbolt", "skill_ids": ["sql"]}, {"resource_id": "neetcode-150", "skill_ids": ["sql"]}]
        self.assertEqual(404, self.save(steps=steps).status_code)
        self.assertEqual([], self.listed())
        self.assertEqual({}, self.plan_store.rows)

    def test_invalid_plans_are_422(self) -> None:
        self.assertEqual(422, self.save(title=" ").status_code)
        self.assertEqual(422, self.save(steps=[{"resource_id": "sqlbolt", "skill_ids": ["python"]}]).status_code)

    def test_archive_and_restore(self) -> None:
        plan_id = self.save().json()["id"]
        archived = self.client.patch(f"/plan/saved/{plan_id}", json={"archived": True}, headers=self.headers)
        self.assertEqual(200, archived.status_code, archived.text)
        self.assertIsNotNone(archived.json()["archived_at"])
        self.assertIsNotNone(self.listed()[0]["archived_at"])  # still listed; the page groups it
        restored = self.client.patch(f"/plan/saved/{plan_id}", json={"archived": False}, headers=self.headers).json()
        self.assertIsNone(restored["archived_at"])
        self.assertEqual(422, self.client.patch(f"/plan/saved/{plan_id}", json={"status": "completed"},
                                                headers=self.headers).status_code)

    def test_follow_adds_the_steps_in_the_plans_order(self) -> None:
        first = self.save().json()["id"]
        self.mark("sqlbolt")
        other = self.save(title="Other order", steps=[{"resource_id": "uw-cs-564", "skill_ids": ["sql"]},
                                                      {"resource_id": "sqlbolt", "skill_ids": ["sql"]}]).json()["id"]
        self.client.post(f"/plan/saved/{other}/follow", headers=self.headers)
        response = self.client.post(f"/plan/saved/{first}/follow", headers=self.headers)
        self.assertEqual(200, response.status_code, response.text)
        positions = {item["resource_id"]: item["position"] for item in response.json()["items"]}
        self.assertEqual({"sqlbolt": 1, "uw-cs-564": 2, "uw-data-science-hub": None}, positions)
        statuses = {i["resource_id"]: i["status"] for i in response.json()["items"]}
        self.assertEqual("done", statuses["sqlbolt"])  # done items stay done

    def test_follow_with_no_step_left_is_409(self) -> None:
        plan_id = self.save().json()["id"]
        catalog = [entry for entry in resources_for("data_analyst", "University of Wisconsin–Madison")
                   if entry["id"] not in {"sqlbolt", "uw-cs-564"}]
        with patch("app.api.routes.saved_plans.resources_for", return_value=catalog):
            self.assertEqual(409, self.client.post(f"/plan/saved/{plan_id}/follow", headers=self.headers).status_code)

    def test_delete_keeps_the_saved_resources(self) -> None:
        plan_id = self.save().json()["id"]
        self.client.post(f"/plan/saved/{plan_id}/follow", headers=self.headers)
        self.mark("sqlbolt")
        self.assertEqual(204, self.client.delete(f"/plan/saved/{plan_id}", headers=self.headers).status_code)
        self.assertEqual([], self.listed())
        plan = self.client.get("/plan?job_family=data_analyst", headers=self.headers).json()["items"]
        self.assertEqual({"sqlbolt": "done", "uw-cs-564": "saved", "uw-data-science-hub": "saved"},
                         {item["resource_id"]: item["status"] for item in plan})
        self.assertEqual(404, self.client.delete(f"/plan/saved/{plan_id}", headers=self.headers).status_code)

    def test_another_students_plan_is_404(self) -> None:
        plan_id = self.save().json()["id"]
        other = self.sign_up()
        for method, path, body in (("get", f"/plan/saved/{plan_id}", None),
                                   ("patch", f"/plan/saved/{plan_id}", {"archived": True}),
                                   ("post", f"/plan/saved/{plan_id}/follow", None),
                                   ("delete", f"/plan/saved/{plan_id}", None)):
            with self.subTest(method=method, path=path):
                response = self.client.request(method, path, json=body, headers=other)
                self.assertEqual(404, response.status_code)
        self.assertEqual(1, len(self.listed()))

    def test_a_bad_plan_id_is_422(self) -> None:
        self.assertEqual(422, self.client.get("/plan/saved/not-a-uuid", headers=self.headers).status_code)


if __name__ == "__main__":
    unittest.main()
