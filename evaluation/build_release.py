#!/usr/bin/env python3
"""Build a source archive from the directories intended for distribution."""
import argparse
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = (
    ".agents", ".claude", "agents", "bootstrap", "core", "docs",
    "domains", "knowledge", "manifests", "policies", "schemas", "tests",
    "tools", "workflows", "evaluation/fixtures", "evaluation/heldout",
    "evaluation/reference_solutions",
)
EVIDENCE_DIR = "evaluation/agent_discovery"
PUBLIC_EVIDENCE = (
    "source_pipeline_seven_cases_20261129.json", "skill_use_observed_20261129.json",
    "discovery_size_results.json", "host_entry_size_results.json",
    "prompt_visibility_compact_20261129.json", "ponytail_probe_results_20261129.json",
    "runs/frozen_domain_codex_20261128_01/paired_result.json",
    "runs/frozen_domain_codex_20261128_01/trace_metrics.json",
    "runs/compact_host_pair_20261129/summary.json",
    "runs/design_pair_20261129/summary.json",
    "opencode_native_skill_runtime_summary.json",
    "fastapi_version_runtime_summary.json",
    "explicit_primary_release_summary.json",
)


def source_files():
    for name in SOURCE_DIRS:
        yield from (ROOT / name).rglob("*")
    yield from ROOT.glob("*.md")
    yield from (ROOT / "evaluation").glob("*.py")
    yield from (ROOT / "evaluation").glob("*.txt")
    yield from (ROOT / "evaluation").glob("*cases.json")
    yield from (ROOT / "evaluation").glob("resource_routing_*.json")
    yield from (ROOT / EVIDENCE_DIR).glob("*/pair.json")
    for name in PUBLIC_EVIDENCE:
        yield ROOT / "evaluation" / name
    for name in (".gitignore", "LICENSE", "requirements-ecosystem-optional.txt",
                 "evaluation/tasks.json",
                 f"{EVIDENCE_DIR}/codex.json", f"{EVIDENCE_DIR}/opencode.json"):
        yield ROOT / name


def build(output):
    paths = []
    for path in sorted(set(source_files())):
        relative = path.relative_to(ROOT)
        if any(part.startswith(".") and part not in {".agents", ".claude", ".gitignore"}
               or part == "__pycache__" for part in relative.parts):
            continue
        if path.suffix in {".pyc", ".pyo", ".jsonl", ".zip", ".gz", ".key", ".pem"}:
            continue
        if path.is_symlink():
            target = path.resolve(strict=True)
            directories = (ROOT / ".agents/skills", ROOT / "docs/BrickAITools_Documentation")
            if path.readlink().is_absolute() or not any(target.is_relative_to(base) for base in directories):
                raise ValueError(f"unexpected release symlink: {relative}")
        elif not path.is_file():
            continue
        paths.append((path, relative))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, "x:gz") as archive:
        for path, relative in paths:
            archive.add(path, arcname=f"BrickAITools/{relative.as_posix()}", recursive=False,
                        filter=public_metadata)
    return len(paths)


def public_metadata(entry):
    entry.uid = entry.gid = 0
    entry.uname = entry.gname = ""
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(f"Archived {build(args.output)} files and links to {args.output}")


if __name__ == "__main__":
    main()
