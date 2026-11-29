import json
import unittest
from datetime import date
from pathlib import Path

from core.research.official import lookup, select, verify

ROOT = Path(__file__).resolve().parents[1]
SOURCES = json.loads((ROOT / 'manifests/official_sources.json').read_text())['sources']


class FakeResponse:
    def __init__(self, url, body=b'<html><title>Security - FastAPI</title><p>FastAPI security guide</p></html>'):
        self.url = url
        self.body = body
        self.headers = {'Content-Type': 'text/html'}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def geturl(self):
        return self.url

    def read(self, _size):
        return self.body


class OfficialSourceTests(unittest.TestCase):
    def test_task_selects_specific_reviewed_page(self):
        source = select('latest FastAPI authorization docs', SOURCES, today=date(2026, 11, 29))
        self.assertEqual(source['id'], 'fastapi-security-docs')
        self.assertEqual(select('FastAPI docs', SOURCES, today=date(2026, 11, 29))['id'], 'fastapi-docs')
        self.assertEqual(select('OpenCode skills docs', SOURCES, today=date(2026, 11, 29),
                                version_major=1)['id'], 'opencode-v1-skills-docs')
        self.assertEqual(select('OpenCode skills docs', SOURCES, today=date(2026, 11, 29),
                                version_major=2)['id'], 'opencode-skills-docs')
        self.assertIsNone(select('OpenCode skills docs', SOURCES, today=date(2026, 11, 29),
                                 version_major=3))

    def test_unknown_and_stale_abstain(self):
        self.assertEqual(lookup('underwater harp', sources=SOURCES)['status'], 'no_reviewed_source')
        self.assertIsNone(select('FastAPI docs', SOURCES, today=date(2027, 6, 1)))

    def test_page_check_is_bounded_and_does_not_assert_claim(self):
        source = SOURCES[0]
        result = verify(source, opener=lambda request, timeout: FakeResponse(request.full_url))
        self.assertEqual(result['status'], 'page_reachable')
        self.assertEqual(result['claim_status'], 'unverified')
        self.assertTrue(result['topic_visible'])
        redirected = verify(source, opener=lambda request, timeout: FakeResponse(
            request.full_url.rstrip('/') + '/current/'))
        self.assertEqual(redirected['status'], 'page_reachable')
        self.assertEqual(redirected['final_url'], source['url'].rstrip('/') + '/current/')
        bad = verify(source, opener=lambda request, timeout: FakeResponse('https://evil.example/page'))
        self.assertEqual(bad['status'], 'unavailable')
        self.assertNotIn('title', bad)
        port_change = verify(source, opener=lambda request, timeout: FakeResponse(
            'https://fastapi.tiangolo.com:8443/guide'))
        self.assertEqual(port_change['status'], 'unavailable')
        mismatch = verify(source, opener=lambda request, timeout: FakeResponse(
            request.full_url, b'<html><title>Unrelated page</title><p>No useful material</p></html>'))
        self.assertEqual(mismatch['status'], 'topic_mismatch')
        local = dict(source, url='https://127.0.0.1/private')
        with self.assertRaises(ValueError):
            verify(local, opener=lambda *_: self.fail('network'))

    def test_offline_lookup_does_not_fetch(self):
        got = lookup('FastAPI docs', sources=SOURCES, opener=lambda *_: self.fail('network'))
        self.assertEqual(got['status'], 'candidate_not_checked')
        self.assertEqual(got['source']['url'], 'https://fastapi.tiangolo.com/')

    def test_quote_check_reports_literal_page_text_without_confirming_claim(self):
        source = SOURCES[0]
        opened = lambda request, timeout: FakeResponse(request.full_url)
        found = verify(source, quote='  fastapi  security   guide ', opener=opened)
        self.assertEqual(found['quote_status'], 'found_in_page')
        self.assertEqual(found['claim_status'], 'unverified')
        self.assertEqual(found['final_url'], source['url'])
        self.assertIn('FastAPI security guide', found['quote_context'])
        caveated = verify(source, quote='FastAPI security guide', opener=lambda request, timeout:
                          FakeResponse(request.full_url, b'<html><title>Security - FastAPI</title>'
                                       b'<p>This is not the FastAPI security guide for version 1.</p></html>'))
        self.assertIn('not the FastAPI security guide', caveated['quote_context'])
        self.assertEqual(caveated['claim_status'], 'unverified')
        absent = verify(source, quote='imaginary permission value', opener=opened)
        self.assertEqual(absent['quote_status'], 'not_found_in_page')
        self.assertNotIn('quote_context', absent)
        self.assertEqual(absent['claim_status'], 'unverified')
        with self.assertRaises(ValueError):
            verify(source, quote=' ')
        with self.assertRaises(ValueError):
            lookup('FastAPI docs', quote=' ', sources=SOURCES)

    def test_quote_context_prefers_article_over_navigation(self):
        source = SOURCES[0]
        body = (b'<html><title>Security - FastAPI</title><nav>Security menu link</nav>'
                b'<main><article><p>Security guidance: permissions are optional here.</p>'
                b'</article></main></html>')
        result = verify(source, quote='Security', opener=lambda request, timeout:
                        FakeResponse(request.full_url, body))
        self.assertEqual(result['quote_status'], 'found_in_page')
        self.assertIn('permissions are optional', result['quote_context'])
        self.assertNotIn('menu link', result['quote_context'])

    def test_version_label_must_appear_on_opened_page(self):
        source = next(item for item in SOURCES if item['id'] == 'opencode-v1-skills-docs')
        body = b'<html><title>Agent Skills | OpenCode V1</title><p>OpenCode skills guide</p></html>'
        found = verify(source, opener=lambda request, timeout: FakeResponse(request.full_url, body))
        self.assertEqual(found['status'], 'page_reachable')
        self.assertTrue(found['version_title_marker_found'])
        missing = verify(source, opener=lambda request, timeout: FakeResponse(
            request.full_url, b'<html><title>Agent Skills | OpenCode</title><p>OpenCode skills guide</p></html>'))
        self.assertFalse(missing['version_title_marker_found'])


if __name__ == '__main__':
    unittest.main()
