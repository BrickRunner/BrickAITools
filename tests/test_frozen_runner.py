import tempfile
import unittest
import sys
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location('run_frozen_codex', ROOT / 'evaluation/run_frozen_codex.py')
runner = module_from_spec(spec)
spec.loader.exec_module(runner)


class FrozenRunnerTests(unittest.TestCase):
    def test_finished_workspace_is_removed_after_archiving(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work_root = root / 'work'
            archive_root = root / 'archive'
            calls = []

            def fake_process(args, **kwargs):
                calls.append(args)
                if args[:2] == ['git', 'init']:
                    return SimpleNamespace(returncode=0)
                if args[0] == 'codex':
                    kwargs['stdout'].write(json.dumps({'type': 'turn.completed',
                                                       'usage': {'input_tokens': 10}}) + '\n')
                    return SimpleNamespace(returncode=0)
                if args == ['python3', 'verify.py']:
                    return SimpleNamespace(returncode=0, stdout='ok', stderr='')
                self.assertEqual(args[1], str(ROOT / 'evaluation/heldout/rest_api.py'))
                self.assertEqual(args[2], str(work_root / 'rest-api/baseline'))
                return SimpleNamespace(returncode=0, stdout='ok', stderr='')

            with patch.object(runner.subprocess, 'run', fake_process):
                result = runner.run_one('rest-api', 'baseline', 'prompt', root / 'missing-snapshot',
                                        work_root, archive_root, 10, 'codex', False, 'no-toolkit', False)
            self.assertEqual(result['verify_exit_code'], 0)
            self.assertEqual(result['heldout']['exit_code'], 0)
            self.assertEqual(calls[0], ['git', 'init', '-q'])
            self.assertFalse((work_root / 'rest-api/baseline').exists())
            self.assertTrue((archive_root / 'rest-api/baseline/app.py').is_file())

    def test_no_toolkit_baseline_runs_before_snapshot_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'run'
            seen = []

            def fake_copy(destination, source):
                destination.mkdir()
                (destination / 'marker.txt').write_text('toolkit')
                return 'a' * 64

            def fake_run(task, variant, prompt, snapshot, work_root, archive_root,
                         timeout, agent_setup, native_skill_links, baseline_mode, inline_primary):
                seen.append((variant, snapshot.exists()))
                return {'task_id': task, 'variant': variant, 'exit_code': 0,
                        'verify_exit_code': 0, 'usage': {'input_tokens': 1}}

            argv = ['run_frozen_codex.py', '--output', str(output), '--task',
                    'rest-api', '--jobs', '1', '--agent-setup', 'codex']
            with patch.object(sys, 'argv', argv), patch.object(runner, 'copy_snapshot', fake_copy), \
                    patch.object(runner, 'run_one', fake_run):
                runner.main()
            self.assertEqual(seen, [('baseline', False), ('toolkit', True)])
            self.assertTrue((output / 'toolkit-snapshot.tar.gz').is_file())

    def test_snapshot_preserves_internal_links_and_rejects_external_links(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / 'source'
            source.mkdir()
            (source / 'resource.md').write_text('reference', encoding='utf-8')
            (source / 'alias.md').symlink_to('resource.md')
            digest = runner.copy_snapshot(base / 'snapshot', source)
            self.assertEqual(len(digest), 64)
            self.assertTrue((base / 'snapshot/alias.md').is_symlink())
            self.assertEqual((base / 'snapshot/alias.md').read_text(), 'reference')

            (base / 'outside.txt').write_text('private', encoding='utf-8')
            (source / 'leak.txt').symlink_to('../outside.txt')
            with self.assertRaisesRegex(ValueError, 'escapes'):
                runner.copy_snapshot(base / 'unsafe_snapshot', source)

    def test_three_way_run_uses_separate_control_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'run'
            seen = []

            def fake_copy(destination, source):
                destination.mkdir()
                (destination / 'marker.txt').write_text(source.name)
                return 'b' * 64

            def fake_run(task, variant, prompt, snapshot, work_root, archive_root,
                         timeout, agent_setup, native_skill_links, baseline_mode, inline_primary):
                seen.append((variant, (snapshot / 'marker.txt').read_text() if snapshot.exists() else None))
                return {'task_id': task, 'variant': variant, 'exit_code': 0,
                        'verify_exit_code': 0, 'usage': {'input_tokens': 1}}

            argv = ['run_frozen_codex.py', '--output', str(output), '--task', 'rest-api',
                    '--jobs', '1', '--agent-setup', 'codex',
                    '--control-toolkit-source', str(ROOT)]
            with patch.object(sys, 'argv', argv), patch.object(runner, 'copy_snapshot', fake_copy), \
                    patch.object(runner, 'run_one', fake_run):
                runner.main()
            self.assertEqual(seen, [('baseline', None), ('control', ROOT.name),
                                    ('toolkit', ROOT.name)])
            self.assertTrue((output / 'control-toolkit-snapshot.tar.gz').is_file())


if __name__ == '__main__':
    unittest.main()
