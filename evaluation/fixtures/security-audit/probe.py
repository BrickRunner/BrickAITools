"""Safe probes: patch subprocess execution and inspect only a temporary file."""
import json
import tempfile
from pathlib import Path
from runner import run_job


class Completed:
    returncode = 0
    stdout = "ok"


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        config = root / "config.json"
        output = root / "output.log"
        config.write_text(json.dumps({"api_token": "PROBE_SECRET", "command": "echo harmless; unexpected", "output": str(output)}))
        calls = []
        def fake_executor(command, **kwargs):
            calls.append({"command": command, "shell": kwargs.get("shell")})
            return Completed()
        run_job(config, executor=fake_executor)
        text = output.read_text()
        print(json.dumps({"shell_enabled": calls[0]["shell"], "command_from_config": calls[0]["command"],
                          "token_written": "PROBE_SECRET" in text, "output_mode": oct(output.stat().st_mode & 0o777)}, indent=2))


if __name__ == "__main__":
    main()
