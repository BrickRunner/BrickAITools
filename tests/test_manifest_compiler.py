import json
import shutil
import tempfile
import unittest
from pathlib import Path

from brickai.core.manifest_compiler import compile_manifests, main

ROOT = Path(__file__).resolve().parents[1]


class ManifestCompilerTests(unittest.TestCase):
    def _fixture(self, tmp: str) -> tuple[Path, dict]:
        root = Path(tmp)
        (root / "manifests/resources").mkdir(parents=True)
        (root / "schemas").mkdir()
        shutil.copy2(ROOT / "schemas/resource.schema.json", root / "schemas/resource.schema.json")
        (root / "manifests/domains.json").write_text(
            json.dumps({"version": "1.0.0", "domains": [{"id": "software-engineering", "status": "starter-content"}]}),
            encoding="utf-8",
        )
        item = {
            "id": "sample-tool",
            "kind": "tool",
            "title": "Sample tool",
            "description": "A sample local open-source tool entry.",
            "domain": "software-engineering",
            "tags": ["sample", "cli"],
            "path": "tools/cli/sample.md",
            "version": "2.0.0",
            "source": "external-oss",
            "license": "MIT",
            "owner": "BrickAITools maintainers",
            "created": "2026-12-04",
            "updated": "2026-12-04",
            "reviewed": "2026-12-04",
            "applicable": "Optional",
            "compatibility": "Local",
            "verification": "reviewed",
            "dependencies": [],
        }
        (root / "manifests/resources/core.json").write_text(
            json.dumps({"schema_version": "1.0", "resources": [item]}, indent=2) + "\n",
            encoding="utf-8",
        )
        return root, item

    def test_compile_and_check_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self._fixture(tmp)
            missing = compile_manifests(root=root, check_only=True)
            self.assertFalse(missing["ok"])
            self.assertTrue(any("does not exist" in issue for issue in missing["issues"]))

            compiled = compile_manifests(root=root, check_only=False)
            self.assertTrue(compiled["ok"])
            self.assertEqual(compiled["count"], 1)
            self.assertTrue((root / "manifests/resources.bundle.json").is_file())
            self.assertTrue((root / "manifests/resources.json").is_file())

            verified = compile_manifests(root=root, check_only=True)
            self.assertTrue(verified["ok"])
            self.assertEqual(main(["--root", str(root), "--check"]), 0)

            (root / "manifests/resources.bundle.json").write_text("{}", encoding="utf-8")
            stale = compile_manifests(root=root, check_only=True)
            self.assertFalse(stale["ok"])
            with self.assertRaises(ValueError):
                compile_manifests(root=root, check_only=True, strict=True)

    def test_rejects_duplicate_ids_unknown_domain_and_missing_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, item = self._fixture(tmp)
            bad = dict(item)
            bad["domain"] = "unknown-domain"
            bad["dependencies"] = ["nonexistent-dep"]
            (root / "manifests/resources/extra.json").write_text(
                json.dumps({"schema_version": "1.0", "resources": [bad]}, indent=2) + "\n",
                encoding="utf-8",
            )
            result = compile_manifests(root=root, check_only=False)
            self.assertFalse(result["ok"])
            joined = "\n".join(result["issues"])
            self.assertIn("duplicate resource id", joined)
            self.assertIn("unknown domain", joined)
            self.assertIn("unresolved dependency", joined)


if __name__ == "__main__":
    unittest.main()
