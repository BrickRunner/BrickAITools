import json
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("trace_metrics", ROOT / "evaluation/trace_metrics.py")
trace_metrics = module_from_spec(spec)
spec.loader.exec_module(trace_metrics)


class TraceMetricsTests(unittest.TestCase):
    def test_shell_and_chains_are_parsed_as_reads(self):
        events = [
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'cat README.md && cat verify.py'", "aggregated_output": "abc"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc 'cat README.md'", "aggregated_output": "de"}},
            {"type": "item.completed", "item": {"type": "command_execution", "command": "/bin/zsh -lc \"cat > result.md <<'EOF'\\ncat fake.md\\nEOF\"", "aggregated_output": ""}},
            {"type": "turn.completed", "usage": {"input_tokens": 50, "cached_input_tokens": 10, "output_tokens": 5}},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.jsonl"
            path.write_text("\n".join(json.dumps(event) for event in events) + "\n")
            summary = trace_metrics.summarize(path)
        self.assertEqual(summary["read_paths"], {"README.md": 2, "verify.py": 1})
        self.assertEqual(summary["unique_read_paths"], 2)
        self.assertEqual(summary["repeated_read_paths"], 1)
        self.assertEqual(summary["read_output_characters"], 5)
        self.assertEqual(summary["cached_input_tokens"], 10)


if __name__ == "__main__":
    unittest.main()
