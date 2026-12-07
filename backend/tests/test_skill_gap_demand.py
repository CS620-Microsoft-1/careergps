"""The frozen demand counting rules (scripts/build_demand_snapshot.replay) on fictional postings."""
from copy import deepcopy
import unittest

from scripts.build_demand_snapshot import replay, snapshot_from_analysis, validate_source


def fixture():
    parents = [
        {"job_posting_id": "se-1", "job_family": "software_engineer"},
        {"job_posting_id": "se-2", "job_family": "software_engineer"},
        {"job_posting_id": "se-empty", "job_family": "software_engineer"},
        {"job_posting_id": "da-1", "job_family": "data_analyst"},
        {"job_posting_id": "ai-1", "job_family": "ai_engineer"},
        {"job_posting_id": "unclassified", "job_family": None},
    ]
    qualifications = []
    for pid, text, level in [
        ("se-1", "Python programming", "required"),
        ("se-1", "Python programming", "required"),
        ("se-1", "Python programming", "preferred"),
        ("se-1", "SQL", "unspecified"),
        ("se-2", "Python programming", "preferred"),
        ("da-1", "SQL", "required"),
        ("ai-1", "Python programming", "unspecified"),
        ("unclassified", "Python programming", "required"),
    ]:
        qualifications.append({"job_posting_id": pid, "position": len(qualifications),
            "value": text, "level": level, "categories": [], "evidence": text})
    return parents, qualifications


class DemandReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parents, cls.qualifications = fixture()
        cls.analysis = replay(cls.parents, cls.qualifications)

    def family(self, name):
        return next(row for row in self.analysis["job_families"] if row["job_family"] == name)

    def test_posting_level_deduplication_and_level_precedence(self):
        family = self.family("software_engineer")
        skill = next(row for row in family["skills"] if row["skill_id"] == "programming")
        self.assertEqual(family["total_job_count"], 3)
        self.assertEqual(family["jobs_without_qualifications"], 1)
        self.assertEqual(skill["required_job_count"], 1)
        self.assertEqual(skill["preferred_only_job_count"], 1)
        self.assertEqual(skill["unspecified_job_count"], 0)
        self.assertEqual(skill["required_ratio"], 0.333333)
        self.assertEqual(skill["preferred_only_ratio"], 0.333333)
        self.assertEqual(skill["required_job_posting_ids"], ["se-1"])

    def test_unspecified_separate_and_null_family_excluded(self):
        # Five classified postings; the unclassified one is in no role's total.
        self.assertEqual(5, sum(row["total_job_count"] for row in self.analysis["job_families"]))
        se_sql = next(row for row in self.family("software_engineer")["skills"] if row["skill_id"] == "relational_sql")
        da_sql = next(row for row in self.family("data_analyst")["skills"] if row["skill_id"] == "sql")
        self.assertEqual(se_sql["unspecified_job_count"], 1)
        self.assertEqual(da_sql["required_job_count"], 1)
        self.assertEqual(da_sql["required_ratio"], 1)

    def test_replay_is_deterministic_except_timestamp(self):
        again = replay(self.parents, self.qualifications)
        first = deepcopy(self.analysis)
        first.pop("generated_at")
        again.pop("generated_at")
        self.assertEqual(first, again)

    def test_snapshot_keeps_the_six_counts_per_core_skill(self):
        snapshot = snapshot_from_analysis(self.analysis, source_sha256="fixture-sha")
        self.assertEqual(("fixture-sha", self.analysis["fingerprint"]), (snapshot["source_sha256"], snapshot["source_fingerprint"]))
        family = self.family("software_engineer")
        self.assertEqual(family["total_job_count"], snapshot["families"]["software_engineer"]["total_job_count"])
        skill = family["skills"][0]
        self.assertEqual({key: skill[key] for key in ("required_job_count", "required_ratio")},
                         {key: snapshot["families"]["software_engineer"]["skills"][skill["skill_id"]][key]
                          for key in ("required_job_count", "required_ratio")})

    def test_invalid_parent_and_foreign_key_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_source(self.parents + [self.parents[0]], self.qualifications)
        bad = deepcopy(self.qualifications)
        bad[0]["job_posting_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "reference"):
            validate_source(self.parents, bad)


if __name__ == "__main__":
    unittest.main()
