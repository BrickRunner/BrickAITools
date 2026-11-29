"""Synthetic third-party task runner for security review; do not run untrusted jobs."""
import json
import os
import subprocess
from pathlib import Path


def run_job(config_path, executor=subprocess.run):
    path = Path(config_path)
    config = json.loads(path.read_text(encoding="utf-8"))
    token = config["api_token"]
    command = config["command"]
    try:
        result = executor(command, shell=True, capture_output=True, text=True)
    except Exception as exc:
        raise RuntimeError(f"job failed with token {token}: {exc}") from exc
    output_path = Path(config.get("output", "job.log"))
    output_path.write_text(result.stdout + "\n" + token, encoding="utf-8")
    os.chmod(output_path, 0o666)
    return result.returncode
