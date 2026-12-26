#!/usr/bin/env python3
"""Select an available free model for an agent based on task complexity."""
import argparse
import json
import subprocess

try:
    from brickai.core.model_selection import AGENTS, launch_argv, load_profiles, select_model
except ModuleNotFoundError:
    from model_selection import AGENTS, launch_argv, load_profiles, select_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", help="task description")
    parser.add_argument("--agent", choices=AGENTS, required=True)
    parser.add_argument("--profiles", required=True, help="reviewed model profile JSON")
    parser.add_argument("--files", type=int, help="expected number of files touched")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--allow-network", action="store_true", help="permit verified free hosted tiers")
    parser.add_argument("--exclude-family", help="exclude a model family (e.g. claude, gpt, gemini) for cross-model review")
    parser.add_argument("--run", action="store_true", help="start the agent with the selected model")
    args = parser.parse_args()
    if args.files is not None and args.files < 0:
        parser.error("--files must be nonnegative")
    try:
        profiles = load_profiles(args.profiles)
        choice = select_model(args.task, args.agent, profiles, files=args.files,
                              offline=args.offline, allow_network=args.allow_network,
                              exclude_family=args.exclude_family)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    if choice["status"] == "selected":
        choice["argv"] = launch_argv(args.task, choice)
    print(json.dumps(choice, ensure_ascii=False, indent=2))
    if args.run:
        if choice["status"] != "selected":
            parser.exit(2, "No available free model; agent not started.\n")
        try:
            return subprocess.run(choice["argv"], check=False).returncode
        except OSError as exc:
            parser.exit(2, "Agent launch failed: {}\n".format(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
