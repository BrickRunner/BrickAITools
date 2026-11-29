import tempfile
import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("setup_host", ROOT / "bootstrap/setup_host.py")
setup_host = module_from_spec(spec)
spec.loader.exec_module(setup_host)


class HostSetupTests(unittest.TestCase):
    def test_dry_run_apply_and_idempotency(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            (host / "AGENTS.md").write_text("Existing project instruction")
            self.assertEqual(setup_host.setup(host)[0], ("AGENTS.md", "would append"))
            self.assertEqual((host / "AGENTS.md").read_text(), "Existing project instruction")
            setup_host.setup(host, apply=True)
            content = (host / "AGENTS.md").read_text()
            self.assertIn("Existing project instruction\n", content)
            self.assertIn("<!-- BEGIN BrickAITools -->", content)
            self.assertIn("BrickAITools/.agents/skills/<id>/SKILL.md", content)
            self.assertIn("--installed-version <version>", content)
            self.assertIn("--quote \"<exact text>\"", content)
            self.assertIn("`systematic-debugging`", content)
            self.assertIn("`interface-design`", content)
            self.assertIn("cad-workflow.md", content)
            self.assertIn("BrickAITools/domains/design-cad/cad-workflow.md", content)
            self.assertNotIn("Domain guides (name", content)
            self.assertLess(len(content), len(setup_host.render_entry("BrickAITools", full_index=True)))
            self.assertEqual(setup_host.setup(host, apply=True)[0], ("AGENTS.md", "already present"))
            self.assertEqual((host / "AGENTS.md").read_text(), content)
            self.assertTrue((host / "CLAUDE.md").is_file())
            self.assertTrue((host / "GEMINI.md").is_file())
            result = subprocess.run(
                [sys.executable, "BrickAITools/core/discovery/discover.py", "debug failing test", "--kind", "skill"],
                cwd=host, capture_output=True, text=True, check=True,
            )
            self.assertIn("systematic-debugging", result.stdout)
            clean = subprocess.run(
                [sys.executable, "BrickAITools/core/context.py", "--task", "clean code refactoring TDD"],
                cwd=host, capture_output=True, text=True, check=True,
            )
            self.assertIn("Selected: ub-mode", clean.stdout)

    def test_updates_existing_block_and_preserves_surrounding_text(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            entry = host / "AGENTS.md"
            entry.write_text("Before\n<!-- BEGIN BrickAITools -->\nOld\n<!-- END BrickAITools -->\nAfter\n")
            self.assertEqual(setup_host.setup(host)[0], ("AGENTS.md", "would update"))
            setup_host.setup(host, apply=True)
            body = entry.read_text()
            self.assertTrue(body.startswith("Before\n"))
            self.assertTrue(body.endswith("After\n"))
            self.assertNotIn("Old", body)
            self.assertIn("`systematic-debugging`", body)

    def test_full_index_remains_opt_in_and_updates_compact_block(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            setup_host.setup(host, apply=True, agent="codex")
            compact = (host / "AGENTS.md").read_text()
            self.assertNotIn("Domain guides (name", compact)
            setup_host.setup(host, apply=True, agent="codex", full_index=True)
            expanded = (host / "AGENTS.md").read_text()
            self.assertIn("Domain guides (name", expanded)
            self.assertIn("`ub-mode`", expanded)
            self.assertIn("`statistical-model`", expanded)
            self.assertGreater(len(expanded), len(compact))
            setup_host.setup(host, apply=True, agent="codex")
            self.assertEqual((host / "AGENTS.md").read_text(), compact)

    def test_rejects_incomplete_or_duplicate_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            entry = host / "AGENTS.md"
            entry.write_text("<!-- BEGIN BrickAITools -->\n")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                setup_host.setup(host, apply=True)
            entry.write_text("<!-- BEGIN BrickAITools -->\n<!-- END BrickAITools -->\n<!-- BEGIN BrickAITools -->\n<!-- END BrickAITools -->\n")
            with self.assertRaisesRegex(ValueError, "multiple"):
                setup_host.setup(host, apply=True)

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                setup_host.setup(directory, "../BrickAITools")

    def test_agent_specific_install_only_writes_matching_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            self.assertEqual(setup_host.setup(host, apply=True, agent="codex"), [("AGENTS.md", "appended")])
            self.assertTrue((host / "AGENTS.md").is_file())
            self.assertFalse((host / "CLAUDE.md").exists())
            self.assertFalse((host / "GEMINI.md").exists())

    def test_inline_primary_uses_one_resource_from_regular_readme(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            (host / "README.md").write_text(
                (ROOT / "evaluation/fixtures/complex-debugging/README.md").read_text())
            setup_host.setup(host, apply=True, agent="codex", inline_primary=True)
            content = (host / "AGENTS.md").read_text()
            self.assertIn("Selected: systematic-debugging", content)
            self.assertIn("Reproduce the failure", content)
            self.assertNotIn("Domain guides (name", content)
            self.assertEqual(setup_host.setup(host, apply=True, agent="codex", inline_primary=True),
                             [("AGENTS.md", "already present")])

    def test_explicit_primary_preserves_host_and_web_guidance(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            entry = host / "AGENTS.md"
            entry.write_text("Existing host policy\n")
            args = dict(apply=True, agent="codex", primary_resource="local-rag-pipeline")
            setup_host.setup(host, **args)
            content = entry.read_text()
            self.assertTrue(content.startswith("Existing host policy\n"))
            self.assertIn("Selected: local-rag-pipeline", content)
            self.assertIn("--detect-tool-version opencode", content)
            self.assertEqual(setup_host.setup(host, **args), [("AGENTS.md", "already present")])
            with self.assertRaisesRegex(ValueError, "reviewed Skill"):
                setup_host.setup(host, apply=True, primary_resource="unknown-skill")
            self.assertEqual(entry.read_text(), content)
            setup_host.setup(host, apply=True, agent="codex")
            self.assertNotIn("Selected: local-rag-pipeline", entry.read_text())

    def test_inline_primary_ignores_symlinked_readme(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            (host / "README.md").symlink_to(ROOT / "evaluation/fixtures/complex-debugging/README.md")
            setup_host.setup(host, apply=True, agent="codex", inline_primary=True)
            content = (host / "AGENTS.md").read_text()
            self.assertIn("For a small, familiar task", content)
            self.assertNotIn("Selected: systematic-debugging", content)
            self.assertEqual(setup_host.setup(host, apply=True, agent="opencode"), [("AGENTS.md", "already present")])
            self.assertEqual(setup_host.setup(host, apply=True, agent="claude"), [("CLAUDE.md", "appended")])
            self.assertFalse((host / "GEMINI.md").exists())

    def test_rejects_unknown_agent_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "unknown agent"):
                setup_host.setup(host, apply=True, agent="unknown")
            self.assertFalse((host / "AGENTS.md").exists())

    def test_refuses_symlinked_host_entry_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            (host / "target.md").write_text("Keep this text")
            (host / "GEMINI.md").symlink_to(host / "target.md")
            with self.assertRaisesRegex(ValueError, "nonregular entry"):
                setup_host.setup(host, apply=True)
            self.assertFalse((host / "AGENTS.md").exists())
            self.assertEqual((host / "target.md").read_text(), "Keep this text")


if __name__ == "__main__":
    unittest.main()
