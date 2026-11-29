#!/usr/bin/env python3
"""Run two small matched Codex probes for missing resources and official sources."""
import argparse
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

from run_frozen_codex import ROOT, SETTINGS, copy_snapshot, run_one

TASKS = ('no-resource', 'external-source')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--task', action='append', choices=TASKS)
    parser.add_argument('--variant', action='append', choices=('baseline', 'toolkit'))
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error('output directory already exists')
    output.mkdir(parents=True)
    tasks = args.task or TASKS
    prompts = {task: (ROOT / 'evaluation/fixtures' / task / 'README.md').read_text()
               for task in tasks}
    with tempfile.TemporaryDirectory(prefix='brickaitools-probes-') as temp:
        base = Path(temp)
        snapshot = base / 'snapshot'
        digest = copy_snapshot(snapshot, ROOT)
        with tarfile.open(output / 'toolkit-snapshot.tar.gz', 'w:gz') as archive:
            archive.add(snapshot, arcname='BrickAITools')
        (output / 'manifest.json').write_text(json.dumps({
            'snapshot_sha256': digest, 'model': 'gpt-6.2-sol', 'settings': ' '.join(SETTINGS),
            'prompts': prompts, 'task_versions': {task: '1.1' for task in tasks},
            'execution_order': ' then '.join(args.variant or ('baseline','toolkit')),
            'agent_setup': 'codex',
            'git_initialized': True}, indent=2) + '\n')
        work = base / 'work'
        work.mkdir()
        rows = []
        for variant in (args.variant or ('baseline','toolkit')):
            for task in tasks:
                result = run_one(task,variant,prompts[task],snapshot,work,output,
                                 args.timeout,'codex',False,'no-toolkit',False)
                rows.append(result)
                print(f"{task}/{variant}: exit={result['exit_code']} verify={result['verify_exit_code']} "
                      f"input={(result['usage'] or {}).get('input_tokens')}",flush=True)
        (output / 'results.json').write_text(json.dumps({'runs':rows},indent=2)+'\n')


if __name__=='__main__':
    main()
