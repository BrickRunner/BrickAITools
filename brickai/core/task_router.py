#!/usr/bin/env python3
"""Explain a minimal resource choice without loading unneeded materials."""
import argparse
import json

try:
    from brickai.core.ecosystem import filter_resources, load_registry, metadata, route_task
    from brickai.core.model_selection import launch_argv, load_profiles, select_model
except ModuleNotFoundError:  # direct `python3 core/task_router.py`
    from ecosystem import filter_resources, load_registry, metadata, route_task
    from model_selection import launch_argv, load_profiles, select_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", nargs="?", help="task description")
    parser.add_argument("--offline", action="store_true", help="never recommend a network source")
    parser.add_argument("--agent", choices=("codex", "claude", "opencode", "gemini"))
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--select-model", action="store_true", help="also select a configured free model")
    parser.add_argument("--profiles", help="reviewed model profile JSON; required with --select-model")
    parser.add_argument("--files", type=int, help="expected number of files touched for complexity")
    parser.add_argument("--allow-network-model", action="store_true", help="permit verified free hosted tiers")
    parser.add_argument("--list", action="store_true", help="list admitted resources instead of routing")
    parser.add_argument("--all", action="store_true", help="with --list, include catalog-only and unverified records")
    parser.add_argument("--kind")
    parser.add_argument("--type", dest="resource_type")
    parser.add_argument("--category")
    parser.add_argument("--license")
    parser.add_argument("--cost")
    parser.add_argument("--local", choices=("yes", "no"))
    parser.add_argument("--security")
    parser.add_argument("--integration")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if not args.list and not args.task:
        parser.error("provide task or --list")
    if args.select_model and (args.list or not args.agent or not args.profiles):
        parser.error("--select-model requires a task, --agent and --profiles")
    if args.files is not None and args.files < 0:
        parser.error("--files must be nonnegative")
    resources = load_registry()
    if args.list:
        items = filter_resources(resources, kind=args.kind, resource_type=args.resource_type,
                                 category=args.category,
                                 license=args.license, agent=args.agent, cost=args.cost,
                                 local=None if args.local is None else args.local == "yes",
                                 security=args.security, integration=args.integration,
                                 admitted_only=not args.all)
        print(json.dumps([metadata(item) for item in items], ensure_ascii=False, indent=2))
    else:
        result = route_task(args.task, resources, offline=args.offline,
                            agent=args.agent, limit=args.limit)
        if args.select_model:
            try:
                choice = select_model(args.task, args.agent, load_profiles(args.profiles),
                                      offline=args.offline, allow_network=args.allow_network_model,
                                      files=args.files)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                parser.error(str(exc))
            if choice["status"] == "selected":
                choice["argv"] = launch_argv(args.task, choice)
            result["model_selection"] = choice
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
