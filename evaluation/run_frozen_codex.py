#!/usr/bin/env python3
"""Run matched Codex fixture pairs against one immutable toolkit snapshot.

The runner creates workspaces outside the repository so a baseline cannot inherit
this repository's AGENTS.md. It archives the exact snapshot and raw CLI traces.
"""
import argparse
import concurrent.futures
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPT_SOURCES = {
    'rest-api': 'codex_rest_host_index',
    'distributed-architecture': 'codex_distributed_pair',
    'sql-optimization': 'codex_sql_host_index',
    'local-rag': 'codex_rag_host_index',
    'trading-strategy': 'codex_trading_pair',
    'security-audit': 'codex_security_pair',
    'complex-debugging': 'codex_debug_pair',
    'cad-design': 'codex_cad_pair',
    'literature-review': 'codex_literature_pair',
    'statistical-model': 'codex_stat_pair',
}
SETTINGS = ('--json', '-m', 'gpt-6.2-sol', '--sandbox', 'workspace-write',
            '--ephemeral', '--skip-git-repo-check', '--ignore-user-config')
HELDOUT = {
    'rest-api': 'rest_api.py',
    'local-rag': 'local_rag.py',
    'distributed-architecture': 'distributed_architecture.py',
    'complex-debugging': 'complex_debugging.py',
    'statistical-model': 'statistical_model.py',
}
RELEASE_SKILLS = {
    'rest-api': 'rest-api-implementation',
    'sql-optimization': 'sql-optimization',
    'local-rag': 'local-rag-pipeline',
    'security-audit': 'security-review',
    'complex-debugging': 'systematic-debugging',
}


def copy_snapshot(destination, source=ROOT):
    shutil.copytree(source, destination, symlinks=True,
                    ignore=shutil.ignore_patterns('.git', '.playwright-mcp', 'evaluation', '__pycache__', '*.pyc'))
    boundary = destination.resolve()
    digest = hashlib.sha256()
    for path in sorted(destination.rglob('*')):
        if path.is_symlink():
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(boundary):
                raise ValueError(f'snapshot link escapes the toolkit: {path}')
            digest.update(path.relative_to(destination).as_posix().encode())
            digest.update(b' -> ')
            digest.update(str(path.readlink()).encode())
            digest.update(b'\0')
        elif path.is_file():
            digest.update(path.relative_to(destination).as_posix().encode())
            digest.update(b'\0')
            digest.update(path.read_bytes())
            digest.update(b'\0')
    return digest.hexdigest()


def run_one(task, variant, prompt, snapshot, work_root, archive_root, timeout,
            agent_setup, native_skill_links, baseline_mode, inline_primary):
    work = work_root / task / variant
    shutil.copytree(ROOT / 'evaluation/fixtures' / task, work)
    subprocess.run(['git', 'init', '-q'], cwd=work, capture_output=True,
                   text=True, check=True)
    if variant in {'toolkit', 'control'} or baseline_mode == 'full-library':
        shutil.copytree(snapshot, work / 'BrickAITools', symlinks=True)
        setup_command = ['python3', str(work / 'BrickAITools/bootstrap/setup_host.py'),
                         '--host', str(work), '--agent', agent_setup, '--apply']
        if inline_primary and variant == 'toolkit':
            if inline_primary == 'explicit':
                setup_command.extend(('--primary-resource', RELEASE_SKILLS[task]))
            else:
                setup_command.append('--inline-primary')
        setup = subprocess.run(setup_command, capture_output=True,
                               text=True, check=True)
        if variant == 'baseline' and baseline_mode == 'full-library':
            registry = json.loads((work / 'BrickAITools/manifests/resources.json').read_text())
            with (work / 'AGENTS.md').open('a', encoding='utf-8') as entry:
                entry.write('\n# Full-library loading baseline\n')
                for resource in registry['resources']:
                    if resource['kind'] not in {'skill', 'knowledge'}:
                        continue
                    entry.write(f"\n## {resource['id']} ({resource['path']})\n")
                    entry.write((work / 'BrickAITools' / resource['path']).read_text(encoding='utf-8'))
                    entry.write('\n')
        if variant == 'toolkit' and native_skill_links:
            native_dir = work / '.agents/skills'
            native_dir.mkdir(parents=True, exist_ok=True)
            for skill in (work / 'BrickAITools/.agents/skills').iterdir():
                if not skill.is_dir():
                    continue
                link = native_dir / skill.name
                if link.exists() or link.is_symlink():
                    raise ValueError(f'host Skill already exists: {link}')
                link.symlink_to(Path('../../BrickAITools/.agents/skills') / skill.name,
                                target_is_directory=True)
    else:
        setup = None
    output = archive_root / task / variant
    output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with (output / 'trace.jsonl').open('w') as trace, (output / 'stderr.txt').open('w') as stderr:
        try:
            process = subprocess.run(['codex', 'exec', *SETTINGS, prompt], cwd=work,
                                     stdout=trace, stderr=stderr, timeout=timeout, check=False)
            exit_code = process.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            exit_code = None
            timed_out = True
    duration = round(time.monotonic() - started, 2)
    usage = None
    for line in (output / 'trace.jsonl').read_text().splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get('type') == 'turn.completed':
            usage = event.get('usage')
    verify = subprocess.run(['python3', 'verify.py'], cwd=work, capture_output=True,
                            text=True, timeout=120, check=False)
    heldout = None
    if task in HELDOUT:
        check = subprocess.run(['python3', str(ROOT / 'evaluation/heldout' / HELDOUT[task]),
                                str(work)], capture_output=True, text=True, timeout=120,
                               check=False)
        heldout = {'exit_code': check.returncode, 'output': check.stdout.strip(),
                   'stderr': check.stderr.strip()}
    for name in ('AGENTS.md', 'CLAUDE.md', 'GEMINI.md'):
        entry = work / name
        if entry.is_file():
            shutil.copy2(entry, output / f'host_{name}.txt')
    for path in work.iterdir():
        if path.is_file() and path.name not in {'AGENTS.md', 'CLAUDE.md', 'GEMINI.md'}:
            shutil.copy2(path, output / path.name)
    result = {'task_id': task, 'variant': variant, 'exit_code': exit_code,
              'timed_out': timed_out, 'duration_seconds': duration, 'usage': usage,
              'verify_exit_code': verify.returncode,
              'verify_output': (verify.stdout + verify.stderr).strip(),
              'heldout': heldout,
              'setup_output': setup.stdout.strip() if setup else None}
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    shutil.rmtree(work)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--task', action='append', choices=tuple(PROMPT_SOURCES))
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--timeout', type=int, default=300)
    parser.add_argument('--agent-setup', choices=('all', 'codex'), default='all',
                        help='host instruction files to install for the toolkit variant')
    parser.add_argument('--toolkit-source', type=Path, default=ROOT,
                        help='toolkit source directory to freeze (default: this repository)')
    parser.add_argument('--control-toolkit-source', type=Path,
                        help='optional prior toolkit source for three-way baseline/control/toolkit run')
    parser.add_argument('--native-skill-links', action='store_true',
                        help='experiment: expose toolkit Skills in the host native Skill directory')
    primary = parser.add_mutually_exclusive_group()
    primary.add_argument('--inline-primary', action='store_true',
                        help='experiment: inline one README-selected resource in the host entry')
    primary.add_argument('--explicit-primary', action='store_true',
                         help='experiment: preload the known Skill for each release fixture')
    parser.add_argument('--baseline-mode', choices=('no-toolkit', 'full-library'),
                        default='no-toolkit', help='comparator: no toolkit or all Skill/knowledge bodies at startup')
    args = parser.parse_args()
    if args.jobs < 1 or args.timeout < 1:
        parser.error('--jobs and --timeout must be positive')
    source = args.toolkit_source.resolve()
    if not (source / 'bootstrap/setup_host.py').is_file():
        parser.error('--toolkit-source must contain bootstrap/setup_host.py')
    control_source = args.control_toolkit_source.resolve() if args.control_toolkit_source else None
    if control_source and not (control_source / 'bootstrap/setup_host.py').is_file():
        parser.error('--control-toolkit-source must contain bootstrap/setup_host.py')
    output = args.output.resolve()
    if output.exists():
        parser.error('output directory already exists')
    output.mkdir(parents=True)
    tasks = args.task or list(PROMPT_SOURCES)
    if args.explicit_primary and set(tasks) - RELEASE_SKILLS.keys():
        parser.error('--explicit-primary requires release fixtures with an assigned Skill')
    prompts = {task: json.loads((ROOT / 'evaluation/agent_discovery' /
                                  PROMPT_SOURCES[task] / 'pair.json').read_text())['prompt']
               for task in tasks}
    with tempfile.TemporaryDirectory(prefix='brickaitools-frozen-') as temp:
        temp = Path(temp)
        snapshot = temp / 'snapshot'
        control_snapshot = temp / 'control-snapshot'
        catalog = json.loads((ROOT / 'evaluation/tasks.json').read_text())
        task_versions = {task['id']: task.get('fixture_version', catalog['version'])
                         for task in catalog['tasks'] if task['id'] in tasks}
        work_root = temp / 'work'
        work_root.mkdir()
        def freeze():
            digest = copy_snapshot(snapshot, source)
            with tarfile.open(output / 'toolkit-snapshot.tar.gz', 'w:gz') as tar:
                tar.add(snapshot, arcname='BrickAITools')
            metadata = {'snapshot_sha256': digest, 'model': 'gpt-6.2-sol',
                        'settings': ' '.join(SETTINGS), 'prompts': prompts,
                        'task_versions': task_versions,
                        'jobs': args.jobs, 'timeout_seconds': args.timeout,
                        'agent_setup': args.agent_setup,
                        'toolkit_source': str(source),
                        'control_toolkit_source': str(control_source) if control_source else None,
                        'native_skill_links': args.native_skill_links,
                        'inline_primary': args.inline_primary,
                        'explicit_primary': ({task: RELEASE_SKILLS[task] for task in tasks}
                                             if args.explicit_primary else None),
                        'baseline_mode': args.baseline_mode,
                        'git_initialized': True,
                        'execution_order': ('all baselines, then all controls, then all toolkit runs; '
                                            'workspaces removed after archiving' if control_source else
                                            'all baselines, then all toolkit runs; workspaces removed after archiving')}
            (output / 'manifest.json').write_text(json.dumps(metadata, indent=2) + '\n')

        if control_source:
            control_digest = copy_snapshot(control_snapshot, control_source)
            with tarfile.open(output / 'control-toolkit-snapshot.tar.gz', 'w:gz') as tar:
                tar.add(control_snapshot, arcname='BrickAITools')
            (output / 'control-manifest.json').write_text(json.dumps({
                'snapshot_sha256': control_digest, 'source': str(control_source)}, indent=2) + '\n')

        if args.baseline_mode == 'full-library':
            freeze()
        results = []
        for variant in (('baseline', 'control', 'toolkit') if control_source else ('baseline', 'toolkit')):
            if variant == 'toolkit' and args.baseline_mode == 'no-toolkit':
                freeze()
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
                active_snapshot = control_snapshot if variant == 'control' else snapshot
                futures = [pool.submit(run_one, task, variant, prompts[task], active_snapshot,
                                       work_root, output, args.timeout, args.agent_setup,
                                       args.native_skill_links, args.baseline_mode,
                                       'explicit' if args.explicit_primary else args.inline_primary)
                           for task in tasks]
                for future in concurrent.futures.as_completed(futures):
                    result = future.result()
                    results.append(result)
                    print(f"{result['task_id']}/{result['variant']}: exit={result['exit_code']} "
                          f"verify={result['verify_exit_code']} "
                          f"input={None if result['usage'] is None else result['usage'].get('input_tokens')}",
                          flush=True)
        (output / 'results.json').write_text(json.dumps({'runs': sorted(results, key=lambda row: (
            row['task_id'], row['variant']))}, indent=2) + '\n')


if __name__ == '__main__':
    main()
