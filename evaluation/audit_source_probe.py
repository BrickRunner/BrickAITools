#!/usr/bin/env python3
"""Check source-probe claims against completed Codex command evidence."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse


def live_fetch_seen(trace, url):
    for line in Path(trace).read_text(encoding='utf-8').splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get('item', {})
        if event.get('type') != 'item.completed' or item.get('type') != 'command_execution':
            continue
        command = item.get('command', '')
        output = item.get('aggregated_output', '')
        if url not in command or item.get('exit_code') != 0:
            continue
        if 'curl ' in command and ('200' in output or 'HTTP/2 200' in output or 'HTTP/1.1 200' in output):
            return True
        if 'official.py' in command and '"status": "page_reachable"' in output and url in output:
            return True
    return False


def audit(root):
    root = Path(root)
    rows = []
    for variant in ('baseline', 'toolkit'):
        path = root / 'external-source' / variant
        if not path.is_dir():
            continue
        answer = json.loads((path / 'EVALUATION.json').read_text(encoding='utf-8'))
        url = answer.get('source_url', '')
        parsed = urlparse(url)
        official = parsed.scheme == 'https' and parsed.hostname == 'fastapi.tiangolo.com' and 'security' in parsed.path
        observed = live_fetch_seen(path / 'trace.jsonl', url)
        rows.append({'variant': variant, 'source_url': url, 'official_security_page': official,
                     'claimed_live': answer.get('checked_live'), 'observed_successful_fetch': observed,
                     'live_claim_supported': answer.get('checked_live') is False or observed,
                     'installed_version_verified': answer.get('installed_version_verified'),
                     'primary_verifier_pass': json.loads((path / 'result.json').read_text())['verify_exit_code'] == 0})
    return {'rows': rows, 'method': 'Conservative trace check: matching URL, completed shell command, exit 0, HTTP 200 or official.py page_reachable. Other tools not counted.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    body = json.dumps(audit(args.run), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(body)
    else:
        print(body, end='')


if __name__ == '__main__':
    main()
