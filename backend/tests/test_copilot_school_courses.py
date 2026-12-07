"""Offline checks against the public campus catalog used by Resources."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services.copilot.school_courses import lookup_school_course


class CopilotSchoolCourseTests(unittest.TestCase):
    @staticmethod
    def legacy_564(**changes):
        return {"id": "uw-cs-564", "type": "school_course", "school": "University of Wisconsin–Madison",
                "title": "COMP SCI 564: Database Management Systems", "provider": "UW–Madison course",
                "description": "A database course.", "meta": "Check the course guide for terms",
                "skills": ["sql"], **changes}

    def test_legacy_active_row_can_verify_missing_credits_from_the_same_course_guide_entry(self):
        snapshot = SimpleNamespace(source="database", school_courses=[self.legacy_564()])
        with patch("app.services.catalog_store.get_snapshot", return_value=snapshot):
            result = lookup_school_course("UW-Madison", "CS564")
        self.assertEqual(result["credits"], "4")
        self.assertEqual(result["credits_source"]["url"], "https://guide.wisc.edu/courses/comp_sci/")
        self.assertNotIn("credits", snapshot.school_courses[0])

    def test_legacy_single_subject_row_supports_verified_cross_listings(self):
        course = self.legacy_564(id="uw-cs-506", title="COMP SCI 506: Software Engineering")
        with patch("app.services.catalog_store.get_snapshot", return_value=SimpleNamespace(school_courses=[course])):
            for code in ("COMP SCI 506", "ECE506", "COMP SCI/E C E 506"):
                with self.subTest(code=code):
                    result = lookup_school_course("UW-Madison", code)
                    self.assertIsNotNone(result)
                    self.assertEqual(result["id"], course["id"])
                    self.assertEqual(result.get("credits"), "3")
                    self.assertEqual(result["credits_source"]["url"], "https://guide.wisc.edu/courses/comp_sci/")
            self.assertIsNone(lookup_school_course("UW-Madison", "COMP SCI/STAT 506"))
            course["credits"] = "1–3"
            direct = lookup_school_course("UW-Madison", "ECE 506")
            self.assertIsNotNone(direct)
            self.assertEqual(direct["credits"], "1–3")
            self.assertNotIn("credits_source", direct)

    def test_same_number_does_not_verify_unrelated_cross_listings(self):
        for identifier, stored_subject in (("other-id", "COMP SCI"), ("uw-cs-506", "COMP SCI/STAT")):
            with self.subTest(identifier=identifier, stored_subject=stored_subject):
                course = self.legacy_564(id=identifier, title=f"{stored_subject} 506: Example")
                snapshot = SimpleNamespace(school_courses=[course])
                with patch("app.services.catalog_store.get_snapshot", return_value=snapshot):
                    self.assertIsNone(lookup_school_course("UW-Madison", "ECE 506"))
                    result = lookup_school_course("UW-Madison", f"{stored_subject} 506")
                    self.assertNotIn("credits", result)
                    self.assertNotIn("credits_source", result)

    def test_guide_does_not_replace_existing_credits_or_supply_them_for_another_record(self):
        cases = [
            (self.legacy_564(credits="1-3"), "COMP SCI 564", "1-3"),
            (self.legacy_564(id="different-id"), "COMP SCI 564", None),
            (self.legacy_564(school="Another University"), "COMP SCI 564", None),
            (self.legacy_564(course_code="COMP SCI 565"), "COMP SCI 565", None),
        ]
        for entry, query, expected in cases:
            with self.subTest(entry=entry, query=query):
                snapshot = SimpleNamespace(source="database", school_courses=[entry])
                with patch("app.services.catalog_store.get_snapshot", return_value=snapshot):
                    result = lookup_school_course(entry["school"], query)
                self.assertIsNotNone(result)
                self.assertEqual(result.get("credits"), expected)
                self.assertNotIn("credits_source", result)
        with patch("app.services.catalog_store.get_snapshot", return_value=SimpleNamespace(source="database", school_courses=[])):
            self.assertIsNone(lookup_school_course("UW-Madison", "COMP SCI 564"))

    def test_uw_madison_course_uses_the_recorded_credits_and_description(self):
        for school, code in (("UW–Madison", "COMP SCI 564"), ("UW-Madison", "CS564"),
                             ("University of Wisconsin-Madison", "comp. sci. 564")):
            with self.subTest(school=school, code=code):
                course = lookup_school_course(school, code)
                self.assertEqual(course["id"], "uw-cs-564")
                self.assertEqual(course["credits"], "4")
                self.assertEqual(course["course_code"], "COMP SCI 564")
                self.assertIn("Database Management Systems", course["title"])
                self.assertTrue(course["description"])

    def test_unknown_school_or_exact_code_has_no_result(self):
        for school, code in (("UW–Madison", "COMP SCI 000"), ("UW–Madison", "564"),
                             ("UW–Madison", "COMP SCI 5640"), ("UW–Madison", "STAT 564"),
                             ("UW–Milwaukee", "COMP SCI 564")):
            with self.subTest(school=school, code=code):
                self.assertIsNone(lookup_school_course(school, code))

    def test_cross_listings_and_legacy_course_codes(self):
        for code in ("COMP SCI/MATH 240", "CS 240", "MATH 240"):
            self.assertEqual(lookup_school_course("UW–Madison", code)["id"], "uw-cs-240")
        legacy = lookup_school_course("UW–Madison", "STATS 240")
        self.assertEqual(legacy["course_code"], "STAT 240")
        self.assertNotIn("credits", legacy)

    def test_recorded_ranges_missing_credits_and_same_code_at_other_schools(self):
        entry = dict(id="a", type="school_course", school="甲大学", course_code="LAB 430",
                     title="Laboratory", provider="Campus", meta="Typically 3 credits", skills=[],
                     description="A lab.", credits="1–4", internal_note="internal")
        other = {**entry, "id": "b", "school": "乙大学", "credits": None}
        snapshot = SimpleNamespace(school_courses=[entry, other])
        with patch("app.services.catalog_store.get_snapshot", return_value=snapshot):
            result = lookup_school_course("甲大学", "LAB 430")
            self.assertEqual(result["credits"], "1–4")
            self.assertNotIn("internal_note", result)
            self.assertNotIn("credits", lookup_school_course("乙大学", "LAB 430"))
            self.assertIsNone(lookup_school_course("丙大学", "LAB 430"))

    def test_conflicting_records_and_unavailable_catalog_do_not_issue_a_result(self):
        entry = dict(id="a", type="school_course", school="School", course_code="SCI 100",
                     title="Science", provider="Catalog", description="An introduction.", meta="",
                     skills=[], credits="1")
        conflict = {**entry, "id": "b", "credits": "3"}
        snapshot = SimpleNamespace(school_courses=[entry, conflict])
        with patch("app.services.catalog_store.get_snapshot", return_value=snapshot):
            with self.assertRaises(HTTPException) as caught:
                lookup_school_course("School", "SCI 100")
            self.assertEqual(caught.exception.status_code, 409)
        with patch("app.services.catalog_store.get_snapshot", side_effect=OSError):
            with self.assertRaises(HTTPException) as caught:
                lookup_school_course("School", "SCI 100")
            self.assertEqual(caught.exception.status_code, 503)
