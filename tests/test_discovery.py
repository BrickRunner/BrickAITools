import json
import unittest
from pathlib import Path

from importlib.util import module_from_spec, spec_from_file_location

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("discover", ROOT / "core/discovery/discover.py")
module = module_from_spec(spec)
spec.loader.exec_module(module)


class DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = json.loads((ROOT / "manifests/resources.json").read_text())["resources"]

    def test_debugging_routes_to_skill(self):
        results = module.rank("debug failing software test", self.items, kind="skill")
        self.assertEqual(results[0][1]["id"], "systematic-debugging")

    def test_domain_filter(self):
        results = module.rank("security audit", self.items, domain="cybersecurity")
        self.assertTrue(results)
        self.assertTrue(all(item["domain"] == "cybersecurity" for _, item in results))

    def test_unmatched_query(self):
        self.assertEqual(module.rank("xyzzyquux", self.items), [])
        self.assertEqual(module.rank("xyzzyquux", self.items, domain="software-engineering"), [])

    def test_russian_debugging_query(self):
        results = module.rank("отладка падающего теста", self.items, kind="skill")
        self.assertEqual(results[0][1]["id"], "systematic-debugging")

    def test_clean_code_query_selects_ub_mode(self):
        for query in ("clean code refactoring TDD", "чистый качественный код с TDD и рефакторингом"):
            with self.subTest(query=query):
                results = module.rank_intent(query, self.items, kind="skill")
                self.assertEqual(results[0][1]["id"], "ub-mode")

    def test_ordinary_implementation_keeps_generic_skill(self):
        results = module.rank_intent("implement a scoped REST endpoint", self.items, kind="skill")
        self.assertNotEqual(results[0][1]["id"], "ub-mode")

    def test_interface_tasks_select_design_skill_without_displacing_specialists(self):
        cases = {
            "Design a distinctive SaaS landing page": "interface-design",
            "Create a responsive analytics dashboard": "interface-design",
            "Improve a React component": "interface-design",
            "Make an animated hero from Hero Guide": "interface-design",
            "Создай дизайн интерфейса мобильного приложения": "interface-design",
            "Review keyboard accessibility of the checkout form": "usability-review",
            "CAD design tolerances for a bracket": "cad-workflow",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                from core.ecosystem import admitted
                matches = module.rank_intent(query, [item for item in self.items if admitted(item)])
                self.assertEqual(matches[0][1]["id"], expected)

    def test_defined_scenarios_route_to_expected_resource(self):
        tasks = json.loads((ROOT / "evaluation/tasks.json").read_text())["tasks"]
        for task in tasks:
            with self.subTest(task=task["id"]):
                match = module.rank(task["input"], self.items, task["domain"], task["kind"])
                self.assertTrue(match)
                self.assertEqual(match[0][1]["id"], task["expected_resource"])

    def test_full_task_prompts_route_by_primary_intent(self):
        runner_spec = spec_from_file_location("frozen_runner", ROOT / "evaluation/run_frozen_codex.py")
        runner = module_from_spec(runner_spec)
        runner_spec.loader.exec_module(runner)
        tasks = json.loads((ROOT / "evaluation/tasks.json").read_text())["tasks"]
        for task in tasks:
            with self.subTest(task=task["id"]):
                prompt_path = ROOT / "evaluation/agent_discovery" / runner.PROMPT_SOURCES[task["id"]] / "pair.json"
                prompt = json.loads(prompt_path.read_text())["prompt"]
                match = module.rank_intent(prompt, self.items)
                self.assertTrue(match)
                self.assertEqual(match[0][1]["id"], task["expected_resource"])
                readme = (ROOT / "evaluation/fixtures" / task["id"] / "README.md").read_text()
                from_file = module.rank_intent(readme, self.items)
                self.assertEqual(from_file[0][1]["id"], task["expected_resource"])


if __name__ == "__main__":
    unittest.main()
