#!/usr/bin/env python3
"""Offline registry health: paths, review age and admission status."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

try:
    from brickai.core.ecosystem import admitted, load_registry, metadata
    from brickai.core.policy_guard import validate_command
except ModuleNotFoundError:  # direct `python3 core/health.py`
    from ecosystem import admitted, load_registry, metadata
    from policy_guard import validate_command

ROOT = Path(__file__).resolve().parents[2]
ALLOWED_HOSTS = {"github.com", "docs.github.com", "www.crossref.org"}
SETUP_TARGET_TOOLS: tuple[str, ...] = ("ruff", "biome", "ast-grep", "playwright", "ffmpeg")
INSTRUCTION_FILES: tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
DEFAULT_INSTRUCTION_MAX_LINES = 150


def check_instruction_budget(
    root: Path | str = ROOT,
    *,
    max_lines: int = DEFAULT_INSTRUCTION_MAX_LINES,
) -> dict[str, Any]:
    """Check root AI instruction files against the Rule Graduation line budget."""
    workspace_root = Path(root).resolve()
    files: list[dict[str, Any]] = []
    bloated: list[str] = []
    for name in INSTRUCTION_FILES:
        path = workspace_root / name
        if not path.is_file():
            continue
        line_count = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
        status = "bloated" if line_count > max_lines else "ok"
        if status == "bloated":
            bloated.append(name)
        files.append(
            {
                "file": name,
                "lines": line_count,
                "max_lines": max_lines,
                "status": status,
            }
        )
    return {
        "ok": len(bloated) == 0,
        "max_lines": max_lines,
        "files": files,
        "bloated_files": bloated,
        "remediation": (
            f"Rule Graduation required for {', '.join(bloated)}: compile enforceable rules into linters/tests "
            f"or move module-specific rules into path-scoped AGENTS.md files (budget <= {max_lines} lines)."
            if bloated
            else ""
        ),
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def link_status(url, timeout=5):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        return "not_checked"
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "BrickAITools-health/1.0"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as response:
            return "reachable" if response.status == 200 else "unknown"
    except urllib.error.HTTPError as exc:
        return "unreachable" if exc.code in (404, 410) else "unknown"
    except (urllib.error.URLError, OSError, TimeoutError):
        return "unknown"


def check(resources, *, root=ROOT, today=None, max_age_days=180, network=False):
    today = today or date.today()
    rows = []
    for item in resources:
        meta = metadata(item)
        rel = Path(item["path"])
        resolved = (Path(root) / rel).resolve()
        path_ok = not rel.is_absolute() and ".." not in rel.parts and resolved.is_relative_to(Path(root).resolve()) and resolved.is_file()
        reviewed = meta["last_verified_at"]
        try:
            age = (today - date.fromisoformat(reviewed)).days if reviewed else None
        except (TypeError, ValueError):
            age = None
        status = "missing" if not path_ok else "stale" if age is None or age > max_age_days else "available"
        row = {"id": item["id"], "status": status,
               "age_days": age, "admitted": admitted(item) and status == "available"}
        if item.get("ecosystem", {}).get("category") == "mcp":
            row["node_available"] = shutil.which("node") is not None
        if network and meta["official_url"]:
            row["url_status"] = link_status(meta["official_url"])
        rows.append(row)
    return rows


def doctor_report(root=ROOT):
    """Comprehensive v2.0.0 environment & repository diagnostics (`brickai doctor`)."""
    import sqlite3

    root = Path(root).resolve()
    optional_tools = {
        "node": shutil.which("node"),
        "npx": shutil.which("npx"),
        "playwright": shutil.which("playwright"),
        "ast-grep": shutil.which("ast-grep"),
        "ruff": shutil.which("ruff"),
        "biome": shutil.which("biome"),
        "ffmpeg": shutil.which("ffmpeg"),
        "gitleaks": shutil.which("gitleaks"),
        "semgrep": shutil.which("semgrep"),
        "osv-scanner": shutil.which("osv-scanner"),
    }
    manifests_ok = False
    manifest_count = 0
    try:
        from brickai.core.manifest_compiler import compile_manifests

        res = compile_manifests(root=root, check_only=True)
        manifests_ok = bool(res.get("ok"))
        manifest_count = int(res.get("count", 0))
    except Exception:
        manifests_ok = False

    db_path = root / ".brickai" / "memory.db"
    memory_status = "uninitialized"
    if db_path.is_file():
        try:
            conn = sqlite3.connect(str(db_path))
            conn.execute("SELECT count(*) FROM memories").fetchone()
            conn.close()
            memory_status = "healthy"
        except sqlite3.Error as exc:
            memory_status = f"error: {exc}"

    return {
        "ok": sys.version_info >= (3, 9) and manifests_ok,
        "python": {"version": platform.python_version(), "executable": sys.executable, "supported": sys.version_info >= (3, 9)},
        "manifests": {"ok": manifests_ok, "resource_count": manifest_count},
        "memory_db": {"path": str(db_path), "status": memory_status},
        "instruction_budget": check_instruction_budget(root=root),
        "optional_tools": {
            name: {"installed": bool(path), "path": path}
            for name, path in optional_tools.items()
        },
    }


def _normalized_os() -> str:
    raw = platform.system().strip().lower()
    if raw == "darwin":
        return "darwin"
    if raw.startswith("win"):
        return "windows"
    return "linux"


def _quote_executable(executable: str, os_name: str) -> str:
    if os_name == "windows":
        return f'"{executable}"' if " " in executable else executable
    return shlex.quote(executable)


def _tool_install_spec(
    tool: str,
    *,
    os_name: str,
    py_cmd: str,
    in_venv: bool,
    has_brew: bool,
    has_npm: bool,
    has_sudo: bool,
) -> dict[str, Any]:
    if tool == "ruff":
        pip_cmd = f"{py_cmd} -m pip install ruff"
        if os_name == "darwin" and has_brew and not in_venv:
            return {
                "tool": "ruff",
                "manager": "brew",
                "commands": ["brew install ruff"],
                "alternatives": [pip_cmd],
                "purpose": "Fast Python linter and formatter for brickai autofix.",
            }
        alts = ["brew install ruff"] if os_name == "darwin" else []
        return {
            "tool": "ruff",
            "manager": "pip",
            "commands": [pip_cmd],
            "alternatives": alts,
            "purpose": "Fast Python linter and formatter for brickai autofix.",
        }

    if tool == "biome":
        npm_cmd = "npm install -g @biomejs/biome"
        if os_name == "darwin" and (has_brew or not has_npm):
            return {
                "tool": "biome",
                "manager": "brew",
                "commands": ["brew install biome"],
                "alternatives": [npm_cmd],
                "purpose": "Fast JS/TS/CSS/JSON formatter and linter for brickai autofix.",
            }
        alts = ["brew install biome"] if os_name in ("darwin", "linux") else ["winget install --id biomejs.biome -e"]
        return {
            "tool": "biome",
            "manager": "npm",
            "commands": [npm_cmd],
            "alternatives": alts,
            "purpose": "Fast JS/TS/CSS/JSON formatter and linter for brickai autofix.",
        }

    if tool == "ast-grep":
        npm_cmd = "npm install -g @ast-grep/cli"
        pip_cmd = f"{py_cmd} -m pip install ast-grep-cli"
        if os_name == "darwin" and (has_brew or not has_npm):
            return {
                "tool": "ast-grep",
                "manager": "brew",
                "commands": ["brew install ast-grep"],
                "alternatives": [npm_cmd, pip_cmd],
                "purpose": "Structural AST codemod engine for polyglot brickai patch.",
            }
        if has_npm:
            return {
                "tool": "ast-grep",
                "manager": "npm",
                "commands": [npm_cmd],
                "alternatives": [pip_cmd],
                "purpose": "Structural AST codemod engine for polyglot brickai patch.",
            }
        return {
            "tool": "ast-grep",
            "manager": "pip",
            "commands": [pip_cmd],
            "alternatives": [npm_cmd],
            "purpose": "Structural AST codemod engine for polyglot brickai patch.",
        }

    if tool == "playwright":
        return {
            "tool": "playwright",
            "manager": "pip",
            "commands": [
                f"{py_cmd} -m pip install playwright",
                f"{py_cmd} -m playwright install chromium",
            ],
            "alternatives": [],
            "purpose": "Headless browser verification for web-verify, web-extract, and deck verify.",
        }

    if tool == "ffmpeg":
        if os_name == "darwin":
            return {
                "tool": "ffmpeg",
                "manager": "brew",
                "commands": ["brew install ffmpeg"],
                "alternatives": [],
                "purpose": "Audio/video muxing and MP4 rendering for brickai video render.",
            }
        if os_name == "windows":
            if shutil.which("scoop") and not shutil.which("winget"):
                return {
                    "tool": "ffmpeg",
                    "manager": "scoop",
                    "commands": ["scoop install ffmpeg"],
                    "alternatives": ["winget install --id Gyan.FFmpeg -e"],
                    "purpose": "Audio/video muxing and MP4 rendering for brickai video render.",
                }
            if shutil.which("choco") and not shutil.which("winget"):
                return {
                    "tool": "ffmpeg",
                    "manager": "choco",
                    "commands": ["choco install -y ffmpeg"],
                    "alternatives": ["winget install --id Gyan.FFmpeg -e"],
                    "purpose": "Audio/video muxing and MP4 rendering for brickai video render.",
                }
            return {
                "tool": "ffmpeg",
                "manager": "winget",
                "commands": ["winget install --id Gyan.FFmpeg -e"],
                "alternatives": ["scoop install ffmpeg", "choco install -y ffmpeg"],
                "purpose": "Audio/video muxing and MP4 rendering for brickai video render.",
            }
        is_root = getattr(os, "geteuid", lambda: 1000)() == 0
        sudo_prefix = "sudo " if (has_sudo and not is_root) else ""
        if shutil.which("apt-get"):
            mgr, cmd = "apt", f"{sudo_prefix}apt-get install -y ffmpeg"
        elif shutil.which("dnf"):
            mgr, cmd = "dnf", f"{sudo_prefix}dnf install -y ffmpeg"
        elif shutil.which("pacman"):
            mgr, cmd = "pacman", f"{sudo_prefix}pacman -S --noconfirm ffmpeg"
        elif shutil.which("apk"):
            mgr, cmd = "apk", f"{sudo_prefix}apk add ffmpeg"
        elif has_brew:
            mgr, cmd = "brew", "brew install ffmpeg"
        else:
            mgr, cmd = "apt", f"{sudo_prefix}apt-get install -y ffmpeg"
        return {
            "tool": "ffmpeg",
            "manager": mgr,
            "commands": [cmd],
            "alternatives": ["brew install ffmpeg"] if mgr != "brew" else [],
            "purpose": "Audio/video muxing and MP4 rendering for brickai video render.",
        }

    raise ValueError(f"Unsupported optional tool: {tool}")


def setup_tools_plan(root: str | Path = ROOT) -> dict[str, Any]:
    """Build a safe, OS-aware install plan for missing optional toolchain binaries."""
    resolved_root = Path(root).resolve()
    report = doctor_report(root=resolved_root)
    optional_tools = report.get("optional_tools", {})

    os_name = _normalized_os()
    has_brew = shutil.which("brew") is not None
    has_npm = shutil.which("npm") is not None
    has_sudo = shutil.which("sudo") is not None
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    py_cmd = _quote_executable(sys.executable, os_name)

    installed: list[str] = []
    missing: list[str] = []
    plan: list[dict[str, Any]] = []
    all_commands: list[str] = []

    for tool in SETUP_TARGET_TOOLS:
        tool_info = optional_tools.get(tool)
        if isinstance(tool_info, dict):
            is_present = bool(tool_info.get("installed"))
        else:
            is_present = shutil.which(tool) is not None

        if is_present:
            installed.append(tool)
            continue

        missing.append(tool)
        spec = _tool_install_spec(
            tool,
            os_name=os_name,
            py_cmd=py_cmd,
            in_venv=in_venv,
            has_brew=has_brew,
            has_npm=has_npm,
            has_sudo=has_sudo,
        )
        for cmd in spec["commands"]:
            validate_command(cmd)
        for alt in spec["alternatives"]:
            validate_command(alt)

        combined_command = " && ".join(spec["commands"])
        plan.append(
            {
                "tool": spec["tool"],
                "manager": spec["manager"],
                "command": combined_command,
                "commands": list(spec["commands"]),
                "alternatives": list(spec["alternatives"]),
                "purpose": spec["purpose"],
            }
        )
        all_commands.extend(spec["commands"])

    return {
        "ok": True,
        "root": str(resolved_root),
        "os": os_name,
        "platform": platform.platform(),
        "target_tools": list(SETUP_TARGET_TOOLS),
        "installed": installed,
        "missing": missing,
        "all_installed": len(missing) == 0,
        "applied": False,
        "plan": plan,
        "commands": all_commands,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-age-days", type=int, default=180)
    parser.add_argument("--network", action="store_true", help="HEAD-check allowlisted official URLs")
    args = parser.parse_args()
    if args.max_age_days < 0:
        parser.error("max-age-days must be nonnegative")
    print(json.dumps(check(load_registry(), max_age_days=args.max_age_days,
                           network=args.network), indent=2))


if __name__ == "__main__":
    main()
