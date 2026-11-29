import json
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.ecosystem import load_registry
from core.research.search import _public_homepage
from core.research.task_sources import detect_installed_version, investigate, search_phrase

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "manifests/official_sources.json").read_text())["sources"]


def checked(source):
    return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
            "title": "Security - FastAPI", "url": source["url"],
            "final_url": source["url"]}


def empty_search(query, provider, limit=3):
    return {"status": "ok", "results": [], "retrieved_at": "2026-11-29T10:00:00Z"}


class TaskSourcesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_registry()

    def call(self, task, **kwargs):
        return investigate(task, catalog=CATALOG, registry=self.registry,
                           page_check=checked, public_search=empty_search, **kwargs)

    def test_local_knowledge_does_not_fetch(self):
        result = self.call("debug a failing cache test")
        self.assertEqual(result["status"], "local_only")
        self.assertFalse(result["internet_needed"])
        self.assertEqual(result["search_queries"], [])

    def test_current_official_page_is_checked_but_claim_is_not(self):
        result = self.call("latest FastAPI authorization documentation")
        self.assertEqual(result["status"], "source_checked_claim_unverified")
        self.assertEqual(result["selected_source"],
                         "https://fastapi.tiangolo.com/tutorial/security/")
        self.assertEqual(result["claim_status"], "unverified")
        self.assertTrue(result["checked_live"])
        self.assertEqual(result["checked_url"], result["selected_source"])
        self.assertEqual(result["candidates"][0]["authority"], "reviewed_catalog")

    def test_checked_url_tracks_same_host_redirect(self):
        def redirected(source):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Security - FastAPI",
                    "final_url": source["url"].rstrip("/") + "/oauth2/"}
        result = investigate("latest FastAPI authorization documentation",
                             catalog=CATALOG, registry=self.registry,
                             page_check=redirected, public_search=empty_search)
        self.assertEqual(result["checked_url"],
                         "https://fastapi.tiangolo.com/tutorial/security/oauth2/")
        self.assertEqual(result["selected_source"], result["checked_url"])
        self.assertEqual(result["candidates"][0]["url"],
                         "https://fastapi.tiangolo.com/tutorial/security/")

    def test_inconsistent_page_check_cannot_claim_live_check(self):
        def wrong_host(source):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "final_url": "https://unreviewed.example/guide"}
        result = investigate("latest FastAPI authorization documentation",
                             catalog=CATALOG, registry=self.registry,
                             page_check=wrong_host, public_search=empty_search)
        self.assertFalse(result["checked_live"])
        self.assertIsNone(result["checked_url"])
        self.assertEqual(result["status"], "reviewed_source_unavailable")

    def test_page_check_without_final_url_cannot_claim_live_check(self):
        def incomplete(source):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z"}
        result = investigate("latest FastAPI authorization documentation",
                             catalog=CATALOG, registry=self.registry,
                             page_check=incomplete, public_search=empty_search)
        self.assertFalse(result["checked_live"])
        self.assertEqual(result["candidates"][0]["page_status"], "missing_final_url")

    def test_explicit_official_documentation_requires_network_without_latest(self):
        task = "official FastAPI security documentation OAuth2 scopes authorization existing service"
        offline = self.call(task, offline=True)
        self.assertTrue(offline["internet_needed"])
        self.assertEqual(offline["status"], "offline_needs_sources")
        self.assertFalse(offline["checked_live"])
        checked_result = self.call(task)
        self.assertEqual(checked_result["status"], "source_checked_claim_unverified")
        self.assertTrue(checked_result["checked_live"])

    def test_multiple_scientific_sources_are_discovery_only(self):
        def papers(query, provider, limit=3):
            self.assertEqual(provider, "crossref")
            return {"status": "ok", "retrieved_at": "2026-11-29T10:00:00Z",
                    "results": [{"url": "https://doi.org/10.1234/example", "title": "Example",
                                 "source_type": "scholarly_metadata"}]}
        result = investigate("review current scientific literature from multiple independent sources",
                             catalog=CATALOG, registry=self.registry, page_check=checked,
                             public_search=papers)
        self.assertEqual(result["status"], "candidates_need_owner_review")
        self.assertIsNone(result["selected_source"])
        self.assertEqual(result["claim_status"], "unverified")

    def test_conflicting_claim_needs_independent_evidence(self):
        result = self.call("compare contradictory FastAPI security documentation with implementation")
        self.assertEqual(result["status"], "needs_independent_sources")
        self.assertTrue(result["selected_source"].startswith("https://fastapi.tiangolo.com/"))
        self.assertEqual(len(result["search_queries"]), 1)

    def test_stale_catalog_entry_is_not_selected(self):
        old = deepcopy(CATALOG)
        for source in old:
            source["reviewed_at"] = "2020-01-01"
        result = investigate("current OpenCode Skills behavior", catalog=old,
                             registry=self.registry, page_check=checked, public_search=empty_search)
        self.assertEqual(result["status"], "no_reliable_source")
        self.assertIsNone(result["selected_source"])

    def test_no_reliable_source_and_unsafe_search_hit(self):
        def unsafe(query, provider, limit=3):
            return {"status": "ok", "retrieved_at": "2026-11-29T10:00:00Z",
                    "results": [{"url": "http://localhost/secret", "title": "Fake",
                                 "source_type": "public_repository_index"}]}
        result = investigate("latest ImaginarySDK documentation", catalog=CATALOG,
                             registry=self.registry, page_check=checked, public_search=unsafe)
        self.assertEqual(result["status"], "no_reliable_source")
        self.assertEqual(result["candidates"], [])

    def test_unknown_technical_docs_searches_project_name_and_abstains(self):
        def repositories(query, provider, limit=3):
            self.assertEqual((provider, query), ("github", "Litestar"))
            return {"status": "ok", "retrieved_at": "2026-11-29T10:00:00Z",
                    "results": [{"url": "https://github.com/litestar-org/litestar",
                                 "title": "litestar-org/litestar",
                                 "homepage_url": "https://docs.litestar.dev/",
                                 "source_type": "public_repository_index"}]}
        result = investigate("current Litestar dependency injection documentation",
                             catalog=CATALOG, registry=self.registry,
                             page_check=checked, public_search=repositories)
        self.assertEqual(result["status"], "candidates_need_owner_review")
        self.assertIsNone(result["selected_source"])
        self.assertEqual(result["candidates"][0]["relevance"], "exact_repository_name")
        self.assertEqual(result["candidates"][0]["authority"], "unverified_owner")
        self.assertEqual(result["candidates"][0]["homepage_status"], "unverified_metadata")

    def test_russian_official_docs_request_keeps_technology_name(self):
        seen = []
        def repositories(query, provider, limit=3):
            seen.append((query, provider))
            return empty_search(query, provider, limit)
        result = investigate("Найди официальную документацию Litestar по внедрению зависимостей",
                             catalog=CATALOG, registry=self.registry,
                             page_check=checked, public_search=repositories)
        self.assertTrue(result["internet_needed"])
        self.assertEqual(seen, [("Litestar", "github")])
        self.assertEqual(result["status"], "no_reliable_source")

    def test_untrusted_homepage_metadata_is_filtered(self):
        for value in ("http://docs.example.org", "https://localhost/private",
                      "https://127.0.0.1/private", "https://user:pass@example.org/"):
            self.assertIsNone(_public_homepage(value))
        self.assertEqual(_public_homepage("https://docs.example.org/guide"),
                         "https://docs.example.org/guide")

    def test_search_not_helpful_and_offline(self):
        self.assertEqual(self.call("write a SQL query to list rows")["status"], "local_only")
        offline = self.call("latest FastAPI authorization documentation", offline=True)
        self.assertEqual(offline["status"], "offline_needs_sources")
        self.assertEqual(offline["candidates"], [])

    def test_no_configured_provider_does_not_claim_global_absence(self):
        result = self.call("latest quantum submarine patent litigation")
        self.assertEqual(result["status"], "no_suitable_provider")
        self.assertEqual(result["search_queries"], [])
        self.assertIn("does not prove", result["note"])

    def test_query_keeps_specific_terms(self):
        self.assertEqual(search_phrase("latest FastAPI authorization documentation"),
                         "FastAPI authorization")

    def test_quote_requests_network_but_does_not_confirm_claim(self):
        def with_quote(source, quote):
            self.assertEqual(quote, "FastAPI security guide")
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Security - FastAPI", "final_url": source["url"],
                    "quote_status": "found_in_page",
                    "quote_context": "This is not the FastAPI security guide for version 1."}
        result = investigate("FastAPI security", quote="FastAPI security guide",
                             catalog=CATALOG, registry=self.registry,
                             page_check=with_quote, public_search=empty_search)
        self.assertTrue(result["internet_needed"])
        self.assertEqual(result["quote_status"], "found_in_page")
        self.assertIn("not the", result["quote_context"])
        self.assertEqual(result["claim_status"], "unverified")

    def test_missing_quote_is_not_reported_as_found(self):
        def absent(source, quote):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Security - FastAPI", "final_url": source["url"],
                    "quote_status": "not_found_in_page"}
        result = investigate("FastAPI security", quote="imaginary sentinel",
                             catalog=CATALOG, registry=self.registry,
                             page_check=absent, public_search=empty_search)
        self.assertEqual(result["status"], "quote_not_found")
        self.assertEqual(result["quote_status"], "not_found_in_page")
        self.assertEqual(result["claim_status"], "unverified")

    def test_reported_version_selects_matching_docs_without_claiming_behavior(self):
        def v1_page(source):
            self.assertEqual(source["id"], "opencode-v1-skills-docs")
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Agent Skills | OpenCode V1", "final_url": source["url"],
                    "version_title_marker_found": True}
        result = investigate("OpenCode Skills documentation", installed_version="1.18.29",
                             catalog=CATALOG, registry=self.registry,
                             page_check=v1_page, public_search=empty_search)
        self.assertEqual(result["selected_source"], "https://opencode.ai/v1/docs/skills/")
        self.assertEqual(result["version_status"], "major_label_matches_reported")
        self.assertEqual(result["claim_status"], "unverified")
        with self.assertRaises(ValueError):
            self.call("OpenCode Skills documentation", installed_version="latest")

    def test_detected_cli_version_selects_docs_without_trusting_caller(self):
        def v1_page(source):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Agent Skills | OpenCode V1", "final_url": source["url"],
                    "version_title_marker_found": True}
        result = investigate("OpenCode Skills documentation", detect_tool_version="opencode",
                             version_probe=lambda tool: "1.18.29", catalog=CATALOG,
                             registry=self.registry, page_check=v1_page,
                             public_search=empty_search)
        self.assertEqual(result["detected_installed_version"], "1.18.29")
        self.assertEqual(result["installed_version_origin"], "local_cli")
        self.assertEqual(result["version_status"], "major_label_matches_reported")
        with self.assertRaises(ValueError):
            investigate("OpenCode Skills documentation", installed_version="2.0.0",
                        detect_tool_version="opencode", catalog=CATALOG,
                        registry=self.registry, page_check=v1_page,
                        public_search=empty_search)

    def test_cli_version_probe_uses_fixed_read_only_command(self):
        with patch("core.research.task_sources.subprocess.run",
                   return_value=SimpleNamespace(returncode=0, stdout="1.18.29\n")) as run:
            self.assertEqual(detect_installed_version("opencode"), "1.18.29")
            self.assertEqual(run.call_args.args[0], ["opencode", "--version"])
            self.assertEqual(run.call_args.kwargs["timeout"], 5)
        with self.assertRaises(ValueError):
            detect_installed_version("shell")
        with patch("core.research.task_sources.subprocess.run",
                   return_value=SimpleNamespace(returncode=1, stdout="")):
            with self.assertRaises(ValueError):
                detect_installed_version("opencode")

    def test_version_marker_missing_is_not_reported_as_matched(self):
        def wrong_title(source):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Agent Skills | OpenCode", "final_url": source["url"],
                    "version_title_marker_found": False}
        result = investigate("OpenCode Skills documentation", installed_version="1.18.29",
                             catalog=CATALOG, registry=self.registry,
                             page_check=wrong_title, public_search=empty_search)
        self.assertEqual(result["version_status"], "version_title_marker_missing")
        self.assertEqual(result["claim_status"], "unverified")

    def test_versioned_docs_without_installed_version_are_explicitly_unmatched(self):
        def current_page(source):
            return {"status": "page_reachable", "checked_at": "2026-11-29T10:00:00Z",
                    "title": "Agent Skills | OpenCode", "final_url": source["url"]}
        result = investigate("Find official OpenCode Skills documentation",
                             catalog=CATALOG, registry=self.registry,
                             page_check=current_page, public_search=empty_search)
        self.assertEqual(result["version_status"], "installed_version_not_supplied")
        self.assertEqual(result["claim_status"], "unverified")


if __name__ == "__main__":
    unittest.main()
