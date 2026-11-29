#!/usr/bin/env python3
"""Score offline web-routing decisions and reviewed source candidates."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.ecosystem import load_registry, route_task
from core.research.official import lookup


def score(cases):
    resources = load_registry()
    rows = []
    for case in cases:
        route = route_task(case['query'], resources)
        candidate = lookup(case['query'])
        found = (candidate['source'] or {}).get('id')
        rows.append({'id': case['id'], 'query': case['query'],
                     'web_expected': case['web_expected'],
                     'web_routed': bool(route['source_ids']), 'router_status': route['status'],
                     'source_expected': case['source_expected'], 'source_found': found,
                     'source_status': candidate['status'],
                     'decision_correct': bool(route['source_ids']) == case['web_expected'],
                     'source_correct': found == case['source_expected']})
    return {'count': len(rows), 'decision_correct': sum(x['decision_correct'] for x in rows),
            'source_correct': sum(x['source_correct'] for x in rows), 'rows': rows,
            'limitation': 'No factual answer or live page check; see web_source_results_20261129.json'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'evaluation/web_decision_cases.json')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding='utf-8'))['cases']
    body = json.dumps(score(cases), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(body, encoding='utf-8')
    else:
        print(body, end='')


if __name__ == '__main__':
    main()
