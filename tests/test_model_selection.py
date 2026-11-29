import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import date

from core.model_selection import assess_complexity, launch_argv, load_profiles, select_model


ROOT = Path(__file__).resolve().parents[1]


def local(agent, model, tier):
    return dict(agent=agent, model=model, tier=tier, cost_model="free_local",
                provider="ollama", card_required=False,
                mandatory_paid_dependency=False, enabled=True,
                license="Apache-2.0", evidence_url="https://example.org/model-terms",
                verified_at=date.today().isoformat())


class ModelSelectionTests(unittest.TestCase):
    def test_complexity_is_conservative_and_explainable(self):
        self.assertEqual(assess_complexity("fix README typo")["tier"], "fast")
        self.assertEqual(assess_complexity("исправь опечатку в README")["tier"], "fast")
        self.assertEqual(assess_complexity("implement REST API with tests")["tier"], "balanced")
        deep = assess_complexity("разработай архитектуру и интеграцию нескольких сервисов")
        self.assertEqual(deep["tier"], "deep")
        self.assertIn("architecture_or_integration", deep["signals"])
        self.assertEqual(assess_complexity("delete production database")["tier"], "deep")
        self.assertEqual(assess_complexity("unfamiliar request")["tier"], "balanced")
        self.assertEqual(assess_complexity("write code", files=4)["tier"], "balanced")
        with self.assertRaises(ValueError):
            assess_complexity("", files=1)

    def test_selects_minimal_sufficient_installed_local_tier(self):
        profiles = [local("codex", "small:latest", "fast"),
                    local("codex", "medium:latest", "balanced"),
                    local("codex", "large:latest", "deep")]
        installed = {p["model"] for p in profiles}
        self.assertEqual(select_model("README typo", "codex", profiles,
                                      installed_models=installed)["model"], "small:latest")
        self.assertEqual(select_model("implement REST API", "codex", profiles,
                                      installed_models=installed)["model"], "medium:latest")
        self.assertEqual(select_model("security migration across services", "codex", profiles,
                                      installed_models=installed)["model"], "large:latest")
        self.assertEqual(select_model("security migration", "codex", profiles,
                                      installed_models={"small:latest"})["status"], "no_free_model")
        self.assertEqual(select_model("implement REST API", "codex", profiles,
                                      installed_models={"large:latest"})["model"], "large:latest")

    def test_no_implicit_hosted_or_paid_fallback(self):
        hosted = dict(agent="gemini", model="free-example", tier="balanced",
                      cost_model="free_tier", provider="hosted", enabled=True,
                      card_required=False, mandatory_paid_dependency=False,
                      free_limits="10 requests per day", evidence_url="https://example.org/official",
                      license="example terms", verified_at=date.today().isoformat())
        self.assertEqual(select_model("implement API", "gemini", [hosted],
                                      installed_models=set())["status"], "no_free_model")
        self.assertEqual(select_model("implement API", "gemini", [hosted],
                                      offline=True, allow_network=True,
                                      installed_models=set())["status"], "no_free_model")
        self.assertEqual(select_model("implement API", "gemini", [hosted],
                                      allow_network=True, installed_models=set())["model"], "free-example")
        self.assertEqual(select_model("README typo", "claude", [],
                                      installed_models=set())["status"], "no_free_model")

    def test_profile_rejects_unsafe_or_unverified_data(self):
        valid = local("codex", "safe:tag", "fast")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "models.json"
            for change in ({"model": "x;touch /tmp/pwned"},
                           {"cost_model": "paid_required"},
                           {"card_required": True},
                           {"mandatory_paid_dependency": True},
                           {"license": ""},
                           {"evidence_url": "http://localhost/terms"},
                           {"agent": "claude"}):
                item = dict(valid, **change)
                path.write_text(json.dumps({"version": 1, "models": [item]}))
                with self.assertRaises(ValueError):
                    load_profiles(path)
            path.write_text(json.dumps({"version": 1, "models": [valid, copy.deepcopy(valid)]}))
            with self.assertRaises(ValueError):
                load_profiles(path)
            path.write_text(json.dumps({"version": 1, "models": [valid]}))
            self.assertEqual(load_profiles(path), [valid])

    def test_argv_uses_approved_model_without_shell(self):
        for agent, expected in (
            ("codex", ["codex", "exec", "-m", "safe:tag", "--oss", "--local-provider", "ollama", "task"]),
            ("opencode", ["opencode", "run", "-m", "ollama/safe:tag", "task"]),
        ):
            choice = select_model("task", agent, [local(agent, "safe:tag", "balanced")],
                                  installed_models={"safe:tag"})
            self.assertEqual(launch_argv("task", choice), expected)
        for agent, expected in (
            ("claude", ["claude", "-p", "--model", "free-example", "task"]),
            ("gemini", ["gemini", "-m", "free-example", "-p", "task"]),
        ):
            self.assertEqual(launch_argv("task", dict(status="selected", agent=agent,
                                                      model="free-example", provider="hosted")), expected)
        with self.assertRaises(ValueError):
            launch_argv("task", dict(status="no_free_model"))

    def test_cli_integrates_router_and_abstains_without_running(self):
        path = ROOT / "manifests/model_profiles.example.json"
        result = subprocess.run([sys.executable, "core/task_router.py", "fix README typo",
                                 "--agent", "codex", "--select-model", "--profiles", str(path)],
                                cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["model_selection"]["status"], "no_free_model")
        direct = subprocess.run([sys.executable, "core/model_router.py", "fix README typo",
                                 "--agent", "codex", "--profiles", str(path), "--run"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(direct.returncode, 2)
        self.assertIn("agent not started", direct.stderr)

    def test_cli_runs_only_selected_local_model_with_argument_vector(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = root / "models.json"
            profile.write_text(json.dumps({"version": 1, "models": [local("codex", "safe:tag", "fast")]}))
            ollama = root / "ollama"
            ollama.write_text("#!/bin/sh\nprintf 'NAME ID SIZE MODIFIED\\nsafe:tag abc 1GB now\\n'\n")
            ollama.chmod(0o755)
            codex = root / "codex"
            codex.write_text("#!{}\nimport json, os, sys\nopen(os.environ['ARG_LOG'], 'w').write(json.dumps(sys.argv[1:]))\n".format(sys.executable))
            codex.chmod(0o755)
            log = root / "args.json"
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ.get("PATH", ""), ARG_LOG=str(log))
            task = "fix README typo; touch /tmp/brickaitools-must-not-run"
            result = subprocess.run([sys.executable, "core/model_router.py", task,
                                     "--agent", "codex", "--profiles", str(profile), "--run"],
                                    cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["model"], "safe:tag")
            self.assertEqual(json.loads(log.read_text()),
                             ["exec", "-m", "safe:tag", "--oss", "--local-provider", "ollama", task])


if __name__ == "__main__":
    unittest.main()
