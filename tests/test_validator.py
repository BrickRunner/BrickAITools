import json
import shutil
import tempfile
import unittest
from importlib.util import find_spec
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("validator", ROOT / "tests/validate.py")
validator = module_from_spec(spec)
spec.loader.exec_module(validator)


class ValidatorTests(unittest.TestCase):
    def fixture(self, directory):
        root = Path(directory)
        (root / "manifests").mkdir()
        (root / "knowledge").mkdir()
        (root / "knowledge/example.md").write_text("Useful original reference.\n")
        (root / "manifests/domains.json").write_text(json.dumps({"domains": [{"id": "research", "status": "starter-content"}]}))
        item = {
            "id": "example", "kind": "knowledge", "title": "Example reference",
            "description": "A useful example reference.", "domain": "research",
            "tags": ["example"], "path": "knowledge/example.md", "version": "1.0.0",
            "source": "project-authored", "license": "MIT", "reviewed": "2026-11-28",
            "verification": "reviewed", "dependencies": [],
            "owner": "BrickAITools maintainers", "created": "2026-11-28",
            "updated": "2026-11-28", "applicable": "General guidance",
            "compatibility": "Markdown resource"
        }
        (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item]}))
        return root, item

    def test_valid_fixture(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            self.assertEqual(validator.validate(root), ([], 1))

    def test_invalid_json_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            (root / "manifests/resources.json").write_text("{")
            issues, count = validator.validate(root)
            self.assertEqual(count, 0)
            self.assertIn("cannot read registry JSON", issues[0])

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            item["path"] = "../outside.md"
            (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("unsafe path" in issue for issue in issues))

    def test_wrong_metadata_type_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            item["tags"] = "example"
            (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("incomplete metadata" in issue for issue in issues))

    def test_non_string_dependency_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            item["dependencies"] = [{"bad": "value"}]
            (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("dependency must be a string" in issue for issue in issues))

    def test_duplicate_resource_content_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            copy = dict(item)
            copy["id"] = "duplicate"
            copy["path"] = "knowledge/duplicate.md"
            (root / copy["path"]).write_text((root / item["path"]).read_text())
            (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item, copy]}))
            issues, count = validator.validate(root)
            self.assertEqual(count, 2)
            self.assertTrue(any("duplicate resource content" in issue for issue in issues))

    def test_archived_agent_links_do_not_mask_broken_product_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            archived = root / "evaluation/runs/sample/answer.md"
            archived.parent.mkdir(parents=True)
            archived.write_text("[location](runner.py:12)\n")
            self.assertEqual(validator.validate(root), ([], 1))
            product = root / "knowledge/guide.md"
            product.write_text("[missing](absent.md)\n")
            issues, _ = validator.validate(root)
            self.assertTrue(any("knowledge/guide.md: broken link absent.md" in issue
                                for issue in issues))

    def test_review_date_before_update_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            item["updated"] = "2026-11-29"
            (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("date order" in issue for issue in issues))

    def test_paid_external_resource_cannot_be_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            item['source'] = 'https://external.example.org/tool'
            item['ecosystem'] = {'category': 'research', 'cost_model': 'paid_required',
                                 'security_status': 'reviewed', 'integration_status': 'available',
                                 'local_execution': False, 'internet_required': True,
                                 'last_verified_at': '2026-11-28', 'evidence_urls': ['https://external.example.org/pricing'],
                                 'card_required': True, 'mandatory_paid_dependency': True}
            (root / 'manifests/resources.json').write_text(json.dumps({'schema_version': '1.0',
                                                                       'resources': [item]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any('unverified or paid resource cannot be available' in issue for issue in issues))

    def test_benchmark_resource_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            (root / "evaluation").mkdir()
            (root / "evaluation/tasks.json").write_text(json.dumps({"tasks": [{"id": "sample", "expected_resource": "missing", "domain": "research", "kind": "knowledge"}]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("unknown expected resource" in issue for issue in issues))

    def test_official_catalog_rejects_duplicate_and_private_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            record = {"id": "sample", "topic": "sample", "aliases": ["sample"],
                      "intent_terms": [], "url": "https://127.0.0.1/private", "owner": "example",
                      "source_type": "official_documentation", "provenance": "Reviewed page",
                      "license": "check upstream", "reviewed_at": "2026-11-29",
                      "version_scope": "current", "priority": 1}
            (root / "manifests/official_sources.json").write_text(json.dumps({"sources": [record, record]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("unsafe or duplicate URL" in issue for issue in issues))
            self.assertTrue(any("invalid or duplicate ID" in issue for issue in issues))

    def test_official_catalog_rejects_invalid_version_scope_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            record = {"id": "sample", "topic": "sample", "aliases": ["sample"],
                      "intent_terms": [], "url": "https://docs.example.org/sample", "owner": "example",
                      "source_type": "official_documentation", "provenance": "Reviewed page",
                      "license": "check upstream", "reviewed_at": "2026-11-29",
                      "version_scope": "current", "priority": 1,
                      "version_major": True, "version_title_marker": " "}
            (root / "manifests/official_sources.json").write_text(json.dumps({"sources": [record]}))
            issues, _ = validator.validate(root)
            self.assertTrue(any("invalid version major" in issue for issue in issues))
            self.assertTrue(any("invalid version title marker" in issue for issue in issues))

    @unittest.skipUnless(find_spec("jsonschema"), "optional jsonschema package unavailable")
    def test_published_schema_rejects_short_title(self):
        with tempfile.TemporaryDirectory() as directory:
            root, item = self.fixture(directory)
            (root / "schemas").mkdir()
            for name in ("resource.schema.json", "domains.schema.json"):
                shutil.copy2(ROOT / "schemas" / name, root / "schemas" / name)
            item["title"] = "X"
            (root / "manifests/resources.json").write_text(json.dumps({"schema_version": "1.0", "resources": [item]}))
            issues, _ = validator.validate(root, require_schema=True)
            self.assertTrue(any("resources schema" in issue and "too short" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
