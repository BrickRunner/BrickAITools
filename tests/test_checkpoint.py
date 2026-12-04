"""Comprehensive tests for brickai.core.checkpoint and schemas/checkpoint.schema.json."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from brickai.core.checkpoint import list_checkpoints, load_checkpoint, save_checkpoint
from brickai.core.policy_guard import PolicyViolation

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "checkpoint.schema.json"


class CheckpointTests(unittest.TestCase):
    def test_save_load_and_defaults_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            saved = save_checkpoint(
                "task-001_alpha",
                {
                    "spec_summary": "Implement policy guard and checkpoints.",
                    "phase": "implementation",
                    "agent": "codex",
                    "status": "in_progress",
                    "next_steps": ["write tests", "run pytest"],
                    "artifacts": ["brickai/core/policy_guard.py"],
                },
                root=ws,
            )

            expected_path = ws / ".brickai" / "checkpoints" / "task-001_alpha.json"
            self.assertTrue(expected_path.is_file())
            self.assertFalse(saved["spec_approved"])
            self.assertEqual(saved["task_id"], "task-001_alpha")
            self.assertEqual(saved["status"], "in_progress")

            parsed_ts = datetime.fromisoformat(saved["updated_at"])
            self.assertEqual(parsed_ts.tzinfo, timezone.utc)

            loaded = load_checkpoint("task-001_alpha", root=ws)
            self.assertEqual(loaded, saved)
            self.assertIsNone(load_checkpoint("missing-task", root=ws))

            # Minimal defaults
            minimal = save_checkpoint("minimal_2", {}, root=ws)
            self.assertFalse(minimal["spec_approved"])
            self.assertEqual(minimal["spec_summary"], "")
            self.assertEqual(minimal["phase"], "")
            self.assertEqual(minimal["agent"], "")
            self.assertEqual(minimal["status"], "in_progress")
            self.assertEqual(minimal["next_steps"], [])
            self.assertEqual(minimal["artifacts"], [])

    @unittest.skipUnless(find_spec("jsonschema"), "optional jsonschema package unavailable")
    def test_checkpoint_matches_json_schema(self) -> None:
        import jsonschema

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        validator = jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        )

        with tempfile.TemporaryDirectory() as tmp:
            saved = save_checkpoint(
                "schema-check-1",
                {
                    "spec_approved": True,
                    "spec_summary": "Verified schema compliance",
                    "phase": "verification",
                    "agent": "claude",
                    "status": "completed",
                    "next_steps": [],
                    "artifacts": ["schemas/checkpoint.schema.json"],
                },
                root=tmp,
            )
            errors = list(validator.iter_errors(saved))
            self.assertEqual(errors, [])

    def test_redacts_secrets_across_all_string_fields(self) -> None:
        aws_key = "AKIA" + "IOSFODNN7EXAMPLE"
        gh_pat = "ghp_" + "1234567890abcdef1234"
        openai_key = "sk-" + "1234567890abcdef1234"
        google_key = "AIza" + "SyDummyKeyForTests123456789"
        bearer = "Bearer " + "jwt.secret.token"
        password = "password=" + "super_secret_pw"

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            saved = save_checkpoint(
                "secret-task",
                {
                    "spec_summary": f"Uses {aws_key} and {bearer}",
                    "phase": f"phase-{gh_pat}",
                    "agent": f"agent {password}",
                    "next_steps": [f"Rotate {openai_key}"],
                    "artifacts": [f"key={google_key}"],
                },
                root=ws,
            )

            disk_text = (ws / ".brickai" / "checkpoints" / "secret-task.json").read_text(
                encoding="utf-8"
            )
            combined = json.dumps(saved) + disk_text
            for raw_secret in (
                aws_key,
                gh_pat,
                openai_key,
                google_key,
                "jwt.secret.token",
                "super_secret_pw",
            ):
                self.assertNotIn(raw_secret, combined)

            self.assertIn("[REDACTED]", saved["spec_summary"])
            self.assertIn("[REDACTED]", saved["phase"])
            self.assertIn("[REDACTED]", saved["agent"])
            self.assertIn("[REDACTED]", saved["next_steps"][0])
            self.assertIn("[REDACTED]", saved["artifacts"][0])

    def test_task_id_and_field_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for bad_id in ("", "../evil", "a/b", "bad id", "bad.id", "bad-id\n", "a$b"):
                with self.subTest(bad_id=bad_id):
                    with self.assertRaises(ValueError):
                        save_checkpoint(bad_id, {}, root=tmp)
                    with self.assertRaises(ValueError):
                        load_checkpoint(bad_id, root=tmp)

            for bad_data in (
                {"status": "unknown"},
                {"spec_approved": "true"},
                {"next_steps": "not-a-list"},
                {"artifacts": [123]},
                {"task_id": "other-task"},
                {"unexpected": "field"},
            ):
                with self.subTest(bad_data=bad_data):
                    with self.assertRaises(ValueError):
                        save_checkpoint("valid-1", bad_data, root=tmp)

    def test_atomic_write_and_symlink_escape_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            ws = Path(tmp)
            outside = Path(out)
            save_checkpoint("atomic-1", {"spec_summary": "initial"}, root=ws)

            with patch("brickai.core.checkpoint.os.replace", side_effect=OSError("disk error")):
                with self.assertRaises(OSError):
                    save_checkpoint("atomic-1", {"spec_summary": "corrupted"}, root=ws)

            # Original checkpoint intact and no orphan temp files left behind
            loaded = load_checkpoint("atomic-1", root=ws)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded["spec_summary"], "initial")
            checkpoints_dir = ws / ".brickai" / "checkpoints"
            self.assertEqual([p.name for p in checkpoints_dir.iterdir()], ["atomic-1.json"])

            # Symlink escape inside checkpoints directory is blocked
            escape = checkpoints_dir / "escape-task.json"
            escape.symlink_to(outside / "outside.json")
            with self.assertRaises(PolicyViolation):
                load_checkpoint("escape-task", root=ws)
            with self.assertRaises(PolicyViolation):
                save_checkpoint("escape-task", {"spec_summary": "x"}, root=ws)

    def test_list_checkpoints_and_cwd_default_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            self.assertEqual(list_checkpoints(root=ws), [])

            save_checkpoint("task-a", {"status": "in_progress", "phase": "one"}, root=ws)
            save_checkpoint("task-b", {"status": "blocked", "phase": "two"}, root=ws)
            invalid_name_path = ws / ".brickai" / "checkpoints" / "invalid name.json"
            invalid_name_path.write_text("{}", encoding="utf-8")

            listed = list_checkpoints(root=ws)
            self.assertEqual([item["task_id"] for item in listed], ["task-b", "task-a"])

            # Test root=None resolves to cwd when not inside a repo
            old_cwd = Path.cwd()
            try:
                os.chdir(ws)
                save_checkpoint("cwd-task", {"status": "completed"}, root=None)
                self.assertIsNotNone(load_checkpoint("cwd-task", root=None))
            finally:
                os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
