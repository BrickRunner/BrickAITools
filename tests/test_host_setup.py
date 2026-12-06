import json
import tempfile
import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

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

    def test_init_host_standalone_binds_mcp_root_dot(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "pyproject.toml").write_text('[project]\nname="demo"\n', encoding="utf-8")

            with patch.object(setup_host.shutil, "which", return_value="/usr/local/bin/brickai"):
                res = setup_host.init_host(host, host="all", apply=True)
                self.assertTrue(res["ok"])
                self.assertTrue(res["standalone"])
                self.assertEqual(
                    res["mcp_config"],
                    {"command": "brickai", "args": ["mcp", "serve", "--root", "."]},
                )

                mcp_json = json.loads((host / ".mcp.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    mcp_json["mcpServers"]["brickai"]["args"],
                    ["mcp", "serve", "--root", "."],
                )
                gemini_json = json.loads((host / ".gemini" / "settings.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    gemini_json["mcpServers"]["brickai"]["args"],
                    ["mcp", "serve", "--root", "."],
                )
                codex_toml = (host / ".codex" / "config.toml").read_text(encoding="utf-8")
                self.assertIn('args = ["mcp", "serve", "--root", "."]', codex_toml)
                opencode_json = json.loads((host / "opencode.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    opencode_json["mcp"]["brickai"]["command"],
                    ["brickai", "mcp", "serve", "--root", "."],
                )
                brickai_cfg = json.loads((host / ".brickai" / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    brickai_cfg["mcp_server"]["args"],
                    ["mcp", "serve", "--root", "."],
                )

            with patch.object(setup_host.shutil, "which", return_value=None):
                res_py = setup_host.init_host(host, host="claude", dry_run=True)
                self.assertTrue(res_py["standalone"])
                self.assertEqual(
                    res_py["mcp_config"]["args"],
                    ["-m", "brickai.cli", "mcp", "serve", "--root", "."],
                )

    def test_init_host_embedded_and_self_not_standalone(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "BrickAITools").symlink_to(ROOT, target_is_directory=True)
            res_embedded = setup_host.init_host(host, dry_run=True)
            self.assertFalse(res_embedded["standalone"])
            self.assertEqual(res_embedded["toolkit_dir"], "BrickAITools")

        res_self = setup_host.init_host(ROOT, dry_run=True)
        self.assertFalse(res_self["standalone"])
        self.assertEqual(res_self["toolkit_dir"], ".")

    def test_init_host_profiles(self):
        expected_profiles = {
            "minimal": [],
            "fullstack": [
                "backend-distributed",
                "database-migrations",
                "auth-and-payments",
                "qa-automation",
                "appsec-hardening",
            ],
            "creative": [
                "frontend-motion-3d",
                "presentation-studio",
                "video-studio",
                "content-ingestion",
            ],
            "ai-app": [
                "ai-llm-agents",
                "content-ingestion",
                "data-ai-engineering",
                "appsec-hardening",
            ],
        }
        self.assertEqual(setup_host.INIT_PROFILES, expected_profiles)

        for profile_name, expected_packs in expected_profiles.items():
            with tempfile.TemporaryDirectory() as directory:
                host = Path(directory)
                (host / "pyproject.toml").write_text('[project]\nname="demo"\n', encoding="utf-8")
                res = setup_host.init_host(host, host="claude", apply=True, profile=profile_name)
                self.assertEqual(res["profile"], profile_name)
                self.assertEqual(res["activated_domain_packs"], expected_packs)
                cfg = json.loads((host / ".brickai" / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(cfg["profile"], profile_name)
                self.assertEqual(cfg["activated_domain_packs"], expected_packs)

        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)
            (host / "pyproject.toml").write_text('[project]\nname="demo"\n', encoding="utf-8")
            res_auto = setup_host.init_host(host, host="claude", apply=True)
            self.assertEqual(res_auto["profile"], "auto")
            self.assertEqual(res_auto["activated_domain_packs"], res_auto["detected_stack"]["recommended_domain_packs"])
            cfg_auto = json.loads((host / ".brickai" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg_auto["profile"], "auto")

            with self.assertRaisesRegex(ValueError, "unknown profile"):
                setup_host.init_host(host, host="claude", apply=True, profile="invalid-profile")

    def test_init_host_injects_design_dna_when_present(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from brickai.core.memory import save_design_dna

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            global_root = base / "global_home"
            host = base / "project"
            global_root.mkdir()
            host.mkdir()
            (host / "pyproject.toml").write_text('[project]\nname="demo"\n', encoding="utf-8")

            # Without saved Design-DNA, config omits design_dna and DB is not created
            res_empty = setup_host.init_host(
                host, host="claude", apply=True, global_root=global_root
            )
            self.assertNotIn("design_dna", res_empty)
            self.assertFalse((global_root / ".brickai" / "memory.db").exists())
            cfg_empty = json.loads((host / ".brickai" / "config.json").read_text(encoding="utf-8"))
            self.assertNotIn("design_dna", cfg_empty)

            expected_dna = {
                "preferred_theme": "swiss-editorial",
                "palette": {"bg": "#ffffff", "accent": "#111827"},
                "fonts": {"heading": "Space Grotesk", "body": "Inter"},
                "banned_patterns": ["neon-glow"],
                "notes": "High contrast typography.",
            }
            save_design_dna(expected_dna, global_root=global_root)

            res_dry = setup_host.init_host(
                host, host="claude", dry_run=True, global_root=global_root
            )
            self.assertEqual(res_dry["design_dna"], expected_dna)

            res_apply = setup_host.init_host(
                host, host="claude", apply=True, global_root=global_root
            )
            self.assertEqual(res_apply["design_dna"], expected_dna)
            cfg_with_dna = json.loads((host / ".brickai" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg_with_dna["design_dna"], expected_dna)


if __name__ == "__main__":
    unittest.main()
