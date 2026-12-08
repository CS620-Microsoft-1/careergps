import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from sqlalchemy.exc import OperationalError

from app.services.run_cache import DbRunCache, JsonRunCache

RUN_ID = uuid4().hex
KEY = "a" * 64


class JsonRunCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.cache = JsonRunCache(self.root)

    def test_round_trip_keeps_the_old_file_layout(self) -> None:
        self.assertIsNone(self.cache.get(RUN_ID, "project_picks"))
        self.cache.put(RUN_ID, "project_picks", {"source": "agent"})
        self.cache.put(RUN_ID, "action_plan", {"plans": []}, KEY)
        self.assertEqual(self.cache.get(RUN_ID, "project_picks"), {"source": "agent"})
        self.assertEqual(self.cache.get(RUN_ID, "action_plan", KEY), {"plans": []})
        self.assertTrue((self.root / "project_recommendations" / "skill_ids" / f"{RUN_ID}.json").exists())
        self.assertTrue((self.root / "action_plans" / RUN_ID / f"{KEY}.json").exists())

    def test_ids_that_could_escape_the_folder_are_refused(self) -> None:
        with self.assertLogs("app.services.run_cache", "WARNING"):
            self.cache.put("../../etc", "project_picks", {"x": 1})
            self.cache.put(RUN_ID, "action_plan", {"x": 1}, "../x")
            self.assertIsNone(self.cache.get("../../etc", "project_picks"))
        self.assertEqual(list(self.root.rglob("*.json")), [])


class DbRunCacheTest(unittest.TestCase):
    def test_a_database_error_is_a_miss_not_a_failure(self) -> None:
        def broken():
            raise OperationalError("connect", {}, Exception("down"))
        cache = DbRunCache(broken)
        with self.assertLogs("app.services.run_cache", "WARNING") as logs:
            self.assertIsNone(cache.get(RUN_ID, "project_picks"))
            cache.put(RUN_ID, "project_picks", {"source": "agent"})
        self.assertNotIn("down", "".join(logs.output))


if __name__ == "__main__":
    unittest.main()
