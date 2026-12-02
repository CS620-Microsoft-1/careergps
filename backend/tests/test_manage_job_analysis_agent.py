"""The job analysis Agent definition that scripts/manage_job_analysis_agent.py sends to Foundry. Offline."""
import json
import unittest

from scripts.manage_job_analysis_agent import FORMAT_PATH, INSTRUCTIONS_PATH, definition


class AgentDefinitionTests(unittest.TestCase):
    def test_is_a_prompt_agent_with_the_strict_v13_format(self) -> None:
        saved = definition("gpt-6-luna", "medium")
        self.assertEqual(("prompt", "gpt-6-luna", {"effort": "medium"}, []),
                         (saved["kind"], saved["model"], saved["reasoning"], saved["tools"]))
        self.assertEqual(INSTRUCTIONS_PATH.read_text(encoding="utf-8"), saved["instructions"])
        expected = {"type": "json_schema", **json.loads(FORMAT_PATH.read_text(encoding="utf-8"))}
        self.assertEqual(expected, saved["text"]["format"])
        self.assertTrue(saved["text"]["format"]["strict"])
        self.assertEqual("job_posting_analysis", saved["text"]["format"]["name"])


if __name__ == "__main__":
    unittest.main()
