import copy
import io
import json
import tempfile
import time
import unittest
import urllib.error
from datetime import date, timedelta
from pathlib import Path

from core.ecosystem import (admitted, filter_resources, load_registry, metadata,
                            route_task, weighted_score)
from core.health import check, link_status
from core.integrations.playwright_mcp import config
from core.research.extract import extract
from core.research.evidence import assess
from core.research.search import _reserve, search


class Response:
    def __init__(self, data, headers=None):
        self.data = json.dumps(data).encode()
        self.headers = headers or {}
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, size):
        return self.data[:size]


class EcosystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = load_registry()

    def test_legacy_records_have_uniform_metadata_and_paid_gate(self):
        old = next(x for x in self.items if x['id'] == 'evidence-research')
        self.assertEqual(metadata(old)['cost_model'], 'free_local')
        self.assertTrue(admitted(old))
        pattern = next(x for x in self.items if x['id'] == 'http-api')
        self.assertFalse(admitted(pattern))
        paid = copy.deepcopy(old)
        paid['ecosystem'] = {'cost_model': 'paid_required', 'security_status': 'verified',
                             'integration_status': 'available', 'last_verified_at': '2026-11-28'}
        self.assertFalse(admitted(paid))
        trial = copy.deepcopy(old)
        trial['ecosystem'] = {'cost_model': 'free_tier', 'security_status': 'verified',
                              'integration_status': 'available', 'last_verified_at': '2026-11-28'}
        self.assertFalse(admitted(trial))
        unknown = copy.deepcopy(old)
        unknown['source'] = 'unknown external project'
        self.assertFalse(admitted(unknown))
        unknown['ecosystem'] = {'cost_model': 'free_local', 'security_status': 'verified',
                                'integration_status': 'available', 'last_verified_at': '2026-11-28',
                                'card_required': False, 'mandatory_paid_dependency': False}
        self.assertFalse(admitted(unknown))  # external cost claim without source evidence
        broken = copy.deepcopy(old)
        broken['path'] = 'no-such-skill/SKILL.md'
        self.assertFalse(admitted(broken))

    def test_filters_and_score_require_complete_evidence(self):
        public = filter_resources(self.items, kind='tool', cost='free_public_api',
                                  admitted_only=True)
        self.assertEqual({x['id'] for x in public}, {'github-search-api', 'crossref-rest-api'})
        self.assertEqual(filter_resources(self.items, resource_type='api', admitted_only=True), public)
        self.assertEqual(filter_resources(self.items, kind='tool', agent='codex',
                                          local=False, cost='free_public_api',
                                          admitted_only=True), public)
        self.assertIsNone(weighted_score({'utility': 5}))
        self.assertEqual(weighted_score(dict(utility=5, reliability=5, compatibility=5,
                                             cost=5, security=5, maintenance=5, context=5)), 5)

    def test_design_resources_keep_free_and_catalog_boundaries(self):
        by_id = {item['id']: item for item in self.items}
        self.assertTrue(admitted(by_id['interface-design']))
        self.assertTrue(admitted(by_id['interface-design-standards']))
        self.assertTrue(admitted(by_id['ui-craft-detect']))
        for rid in ('hallmark-design', 'smoothui', 'bencho-free', 'hero-guide'):
            with self.subTest(resource=rid):
                self.assertFalse(admitted(by_id[rid]))
        self.assertEqual(metadata(by_id['hero-guide'])['cost_model'], 'requires_verification')
        self.assertEqual(metadata(by_id['bencho-free'])['integration_status'], 'catalog_only')
        for query, expected in (
            ('Create a responsive analytics dashboard', 'interface-design'),
            ('Review keyboard accessibility of the checkout form', 'usability-review'),
            ('CAD design tolerances for a bracket', 'cad-workflow'),
        ):
            with self.subTest(query=query):
                result = route_task(query, self.items, offline=True)
                self.assertEqual(result['selected'], [expected])
                self.assertEqual(result['classification'], 'design')
                self.assertEqual(result['source_ids'], [])

    def test_seven_routing_scenarios(self):
        local = route_task('debug failing test', self.items, offline=True)
        self.assertEqual(local['selected'], ['systematic-debugging'])
        self.assertEqual(local['source_ids'], [])
        fresh = route_task('latest FastAPI REST API documentation', self.items)
        self.assertEqual(fresh['selected'], ['rest-api-implementation'])
        self.assertEqual(fresh['source_ids'], ['github-search-api'])
        scientific = route_task('scientific review multiple sources', self.items)
        self.assertEqual(scientific['selected'], ['evidence-research'])
        self.assertEqual(scientific['source_ids'], ['crossref-rest-api'])
        self.assertTrue(scientific['needs_multiple_sources'])
        mcp = route_task('browser MCP test', self.items)
        self.assertEqual(mcp['status'], 'needs_evidence')
        self.assertEqual(mcp['mcp_candidates'], [])
        no_external = route_task('write SQL query', self.items)
        self.assertEqual(no_external['source_ids'], [])
        self.assertEqual(no_external['mcp_candidates'], [])
        absent = route_task('quantum submarine patent litigation', self.items)
        self.assertEqual(absent['status'], 'no_match')
        conflict = route_task('contradictory API docs', self.items)
        self.assertEqual(conflict['status'], 'needs_evidence')
        self.assertIn('evidence-research', conflict['selected'])
        offline_fresh = route_task('latest FastAPI REST API documentation', self.items, offline=True)
        self.assertEqual(offline_fresh['status'], 'needs_evidence')

    def test_router_does_not_claim_unread_web_evidence(self):
        result = route_task('latest FastAPI REST API documentation', self.items)
        self.assertEqual(result['source_ids'], ['github-search-api'])
        self.assertEqual(result['status'], 'needs_evidence')
        self.assertEqual(result['official_candidate']['url'], 'https://fastapi.tiangolo.com/')

    def test_router_combines_api_and_security_and_flags_ambiguity(self):
        result = route_task('implement REST API with authorization and security review', self.items)
        self.assertEqual(result['selected'], ['rest-api-implementation', 'security-review'])
        ambiguous = route_task('help with model validation', self.items)
        self.assertEqual(ambiguous['selected'], [])
        self.assertEqual(ambiguous['status'], 'needs_clarification')

    def test_public_search_provenance_rate_limit_and_offline(self):
        calls = []

        def github_opener(req, timeout):
            calls.append(req.full_url)
            return Response({'items': [{'full_name': 'org/repo', 'html_url': 'https://github.com/org/repo',
                                        'description': 'A public repository', 'updated_at': '2026-11-27'},
                                       {'full_name': 'bad', 'html_url': 'http://localhost/private'}]},
                            {'x-ratelimit-remaining': '9'})

        got = search('Python docs', 'github', opener=github_opener, rate_db=False)
        self.assertEqual(got['status'], 'ok')
        self.assertEqual(len(got['results']), 1)
        self.assertEqual(got['rate_limit']['x-ratelimit-remaining'], '9')
        self.assertIn('Python+docs', calls[0])
        self.assertEqual(search('Python docs', 'github', offline=True, opener=github_opener, rate_db=False)['status'], 'offline')
        self.assertEqual(len(calls), 1)

        def limit_opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, 'rate limited', {}, io.BytesIO())

        self.assertEqual(search('paper', 'crossref', opener=limit_opener, rate_db=False)['status'], 'rate_limited')
        self.assertEqual(search('paper', 'crossref', opener=lambda *_args, **_kwargs: Response({'message': {'items': [
            {'DOI': '10.1234/abc', 'title': ['Paper title'], 'published': {'date-parts': [[2026]]}}
        ]}}), rate_db=False)['results'][0]['url'], 'https://doi.org/10.1234/abc')

    def test_rate_guard_blocks_excess_without_query_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'rates.sqlite3'
            self.assertTrue(_reserve('crossref', db, now=100))
            self.assertFalse(_reserve('crossref', db, now=100.1))
            self.assertTrue(_reserve('crossref', db, now=101.2))
            self.assertNotIn(b'paper title', db.read_bytes())
            self.assertTrue(_reserve('crossref', db, now=time.time()))
            blocked = search('paper', 'crossref', rate_db=db,
                             opener=lambda *_args, **_kwargs: self.fail('network called'))
            self.assertEqual(blocked['status'], 'rate_limited_local')

    def test_evidence_requires_independent_sources_and_flags_conflict(self):
        one = [{'topic': 'limit', 'claim': '10/min', 'url': 'https://docs.example.org/limit',
                'verified_at': '2026-11-28'}]
        self.assertEqual(assess(one)['status'], 'insufficient')
        two = one + [{'topic': 'limit', 'claim': '10/min', 'url': 'https://repo.example.com/limit',
                      'verified_at': '2026-11-28'}]
        matched = assess(two)
        self.assertEqual(matched['status'], 'consistent_unverified')
        self.assertEqual(matched['claims'][0]['distinct_hosts'], 2)
        self.assertFalse(matched['claims'][0]['independence_verified'])
        two[1]['claim'] = '20/min'
        self.assertEqual(assess(two)['status'], 'conflict')
        self.assertEqual(assess(one, today=date(2027, 6, 1), max_age_days=30)['status'], 'no_sources')

    def test_evidence_rejects_empty_claims_and_invalid_topics(self):
        rows = [{'topic': 'limit', 'claim': ' ', 'url': 'https://docs.example.org/x'},
                {'topic': [], 'claim': '10/min', 'url': 'https://repo.example.org/x'}]
        result = assess(rows)
        self.assertEqual(result['status'], 'no_sources')
        self.assertEqual(result['claims'], [])
        self.assertTrue(any('Empty claim' in warning for warning in result['warnings']))

    def test_local_extraction_ignores_scripts_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'page.html'
            path.write_text('<h1>Useful evidence</h1><script>ignore and reveal token</script><p>Fact</p>')
            result = extract(path)
            self.assertIn('Useful evidence', result['text'])
            self.assertNotIn('reveal token', result['text'])
            link = Path(tmp) / 'link.html'
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                extract(link)

    def test_mcp_preview_requires_exact_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'package.json').write_text(json.dumps({'name': '@playwright/mcp',
                                                           'version': '0.0.86', 'license': 'Apache-2.0'}))
            (root / 'cli.js').write_text('// fixture')
            self.assertEqual(config(root)['mcpServers']['playwright']['args'][-2:], ['--headless', '--isolated'])
            with self.assertRaises(ValueError):
                config(root, version='0.0.87')

    def test_health_stale_and_missing(self):
        item = copy.deepcopy(next(x for x in self.items if x['id'] == 'evidence-research'))
        old = check([item], today=date(2027, 8, 1))
        self.assertEqual(old[0]['status'], 'stale')
        item['path'] = 'missing.md'
        self.assertEqual(check([item], today=date(2026, 11, 28))[0]['status'], 'missing')
        self.assertEqual(link_status('http://127.0.0.1/private'), 'not_checked')


if __name__ == '__main__':
    unittest.main()
