#!/usr/bin/env python3
"""Preview a pinned local Playwright MCP stdio entry; never install or start it."""
import argparse
import json
import shutil
from pathlib import Path

PINNED_VERSION = "0.0.86"


def config(package_root, *, version=PINNED_VERSION):
    root = Path(package_root).resolve()
    manifest = root / "package.json"
    script = root / "cli.js"
    if not manifest.is_file() or manifest.is_symlink() or not script.is_file() or script.is_symlink():
        raise ValueError("Playwright MCP package files missing or symlinked")
    package = json.loads(manifest.read_text(encoding="utf-8"))
    if package.get("name") != "@playwright/mcp" or package.get("version") != version or package.get("license") != "Apache-2.0":
        raise ValueError("package identity, version or license mismatch")
    node = shutil.which("node")
    if not node:
        raise ValueError("Node is unavailable")
    return {"mcpServers": {"playwright": {
        "command": node, "args": [str(script), "--headless", "--isolated"],
        "env": {}}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, required=True)
    parser.add_argument("--version", default=PINNED_VERSION)
    args = parser.parse_args()
    try:
        print(json.dumps(config(args.package_root, version=args.version), indent=2))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
