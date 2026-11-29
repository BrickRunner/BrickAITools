import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AgentEvidenceTests(unittest.TestCase):
    def test_historical_codex_prompt_contains_then_registered_skills(self):
        evidence = json.loads((ROOT / "evaluation/agent_discovery/codex.json").read_text())
        registry = json.loads((ROOT / "manifests/resources.json").read_text())
        current = {item["id"] for item in registry["resources"] if item["kind"] == "skill"}
        observed = set(evidence["skill_names"])
        self.assertTrue(evidence["root_agents_entry_present"])
        self.assertTrue(observed <= current)
        self.assertEqual(evidence["observed_project_skills"], len(observed))
        self.assertLess(evidence["date"], "2026-11-29")
        self.assertNotIn("ub-mode", observed)

    def test_historical_opencode_skill_discovery_is_preserved(self):
        evidence = json.loads((ROOT / "evaluation/agent_discovery/opencode.json").read_text())
        registry = json.loads((ROOT / "manifests/resources.json").read_text())
        current = {item["id"] for item in registry["resources"] if item["kind"] == "skill"}
        actual = {item["name"] for item in evidence["skills"]}
        self.assertTrue(actual <= current)
        self.assertEqual(evidence["observed_project_skills"], len(actual))
        self.assertLess(evidence["date"], "2026-11-29")
        self.assertNotIn("ub-mode", actual)
        self.assertTrue(all(item["content_loaded"] for item in evidence["skills"]))
        self.assertTrue(all((ROOT / item["path"]).is_file() for item in evidence["skills"]))


if __name__ == "__main__":
    unittest.main()
