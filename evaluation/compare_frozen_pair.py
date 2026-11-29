#!/usr/bin/env python3
"""Summarize one frozen baseline/toolkit Codex run from provider usage."""
import argparse
import json
from pathlib import Path

from trace_metrics import summarize


def compare(root):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    rows = []
    for task in sorted(manifest['prompts']):
        row = {'task': task}
        for variant in ('baseline', 'toolkit'):
            path = root / task / variant
            run = json.loads((path / 'result.json').read_text(encoding='utf-8'))
            usage = run.get('usage') or {}
            heldout = run.get('heldout')
            parsed_heldout = None
            if heldout and heldout.get('output'):
                try:
                    parsed_heldout = json.loads(heldout['output'])
                except json.JSONDecodeError:
                    parsed_heldout = {'parse_error': True}
            trace = summarize(path / 'trace.jsonl')
            row[variant] = {'input_tokens': usage.get('input_tokens'),
                            'cached_input_tokens': usage.get('cached_input_tokens'),
                            'output_tokens': usage.get('output_tokens'),
                            'duration_seconds': run['duration_seconds'],
                            'primary_pass': run['exit_code'] == 0 and run['verify_exit_code'] == 0,
                            'heldout': parsed_heldout,
                            'observed_read_paths': trace['read_paths'],
                            'repeated_read_paths': trace['repeated_read_paths']}
            if not isinstance(row[variant]['input_tokens'], int) or not isinstance(row[variant]['output_tokens'], int):
                raise ValueError(f'{task}/{variant}: missing provider usage')
        a, b = row['baseline'], row['toolkit']
        row['input_saving'] = a['input_tokens'] - b['input_tokens']
        row['input_saving_percent'] = round(row['input_saving'] / a['input_tokens'] * 100, 2)
        rows.append(row)
    totals = {variant: {'input_tokens': sum(row[variant]['input_tokens'] for row in rows),
                        'output_tokens': sum(row[variant]['output_tokens'] for row in rows),
                        'primary_passed': sum(row[variant]['primary_pass'] for row in rows),
                        'duration_seconds': round(sum(row[variant]['duration_seconds'] for row in rows), 2)}
              for variant in ('baseline', 'toolkit')}
    a, b = totals['baseline']['input_tokens'], totals['toolkit']['input_tokens']
    return {'source': str(root), 'snapshot_sha256': manifest['snapshot_sha256'],
            'model': manifest['model'], 'settings': manifest['settings'],
            'task_count': len(rows), 'totals': totals,
            'input_saving': a - b,
            'input_saving_percent': round((a - b) / a * 100, 2),
            'rows': rows,
            'limits': ['One run per variant and task', 'Order was baseline then toolkit',
                       'Global Codex context and cache may differ',
                       'Observed read paths cover cat/sed only',
                       'Primary verifier is not full semantic quality']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    body = json.dumps(compare(args.run), ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(body, encoding='utf-8')
    else:
        print(body, end='')


if __name__ == '__main__':
    main()
