#!/usr/bin/env python3
"""Summarize observable shell reads in a Codex JSONL trace; not a full context audit."""
import argparse
import collections
import json
import re
import shlex
from pathlib import Path

READ = re.compile(r"(?:^|[;&\n])\s*(cat|sed)\s+([^\n;&|]+)")


def _script(command):
    try:
        parts = shlex.split(command)
    except ValueError:
        return command
    if len(parts) >= 3 and parts[0].endswith(("/zsh", "/bash", "/sh")) and parts[1] == "-lc":
        return parts[2]
    return command


def summarize(path):
    reads = collections.Counter()
    read_calls = 0
    read_output_characters = 0
    commands = 0
    usage = None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("type") == "turn.completed":
            usage = event.get("usage")
        item = event.get("item", {})
        if event.get("type") != "item.completed" or item.get("type") != "command_execution":
            continue
        commands += 1
        script = _script(item.get("command", ""))
        # Ignore writes/heredocs: parsing their embedded shell text as reads is misleading.
        if "<<" in script or re.search(r"\bcat\s+>", script):
            continue
        found = False
        for match in READ.finditer(script):
            verb, arguments = match.groups()
            try:
                words = shlex.split(arguments)
            except ValueError:
                continue
            if verb == "sed":
                words = [word for word in words if not word.startswith("-") and not re.fullmatch(r"\d+(?:,\d+)?p", word)]
            else:
                words = [word for word in words if not word.startswith("-")]
            for word in words:
                if word and not any(char in word for char in "*?${}()"):
                    reads[word] += 1
                    found = True
        if found:
            read_calls += 1
            read_output_characters += len(item.get("aggregated_output", ""))
    return {
        "source": str(path),
        "method": "Observed completed shell cat/sed reads only; excludes automatic context, other tools, truncated output and heredoc commands",
        "command_executions": commands,
        "read_command_executions": read_calls,
        "unique_read_paths": len(reads),
        "repeated_read_paths": sum(count - 1 for count in reads.values()),
        "read_output_characters": read_output_characters,
        "read_paths": dict(sorted(reads.items())),
        "cached_input_tokens": usage.get("cached_input_tokens") if usage else None,
        "input_tokens": usage.get("input_tokens") if usage else None,
        "output_tokens": usage.get("output_tokens") if usage else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.trace), indent=2))


if __name__ == "__main__":
    main()
