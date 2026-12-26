"""Unified BrickAITools v3.0.0 CLI entrypoint."""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from brickai import __version__
from brickai.core.autofix import (
    GO_EXTS,
    JS_WEB_EXTS,
    PYTHON_EXTS,
    autofix_files,
)
from brickai.core.checkpoint import list_checkpoints, load_checkpoint, save_checkpoint
from brickai.core.context_ast import ALWAYS_EXCLUDED_DIRS, ALWAYS_EXCLUDED_PREFIXES, build_symbol_map
from brickai.core.health import doctor_report, setup_tools_plan
from brickai.core.ingest import ingest_source
from brickai.core.manifest_compiler import compile_manifests
from brickai.core.memory import VALID_KINDS, memory_prune, memory_query, memory_record
from brickai.core.patcher import apply_patch
from brickai.core.paths import repo_root, resolve_within_root
from brickai.core.policy_guard import PolicyViolation, validate_command
from brickai.core.scaffolder import list_scaffolds, run_scaffold
from brickai.core.security_audit import audit_project
from brickai.mcp_server import serve_sse, serve_stdio
from brickai.ui_server import render_control_plane_html, serve_ui

AUTOFIX_SUPPORTED_EXTS = PYTHON_EXTS | JS_WEB_EXTS | GO_EXTS

PINNED_EVAL_RUNS = frozenset(
    {
        "frozen_domain_codex_20261128_01",
        "compact_host_pair_20261129",
        "design_pair_20261129",
    }
)


def init_host(
    target: str | Path = ".",
    host: str = "all",
    apply: bool = False,
    dry_run: bool = False,
    toolkit_dir: str | None = None,
    full_index: bool = False,
    profile: str = "auto",
) -> dict[str, Any]:
    """Delegate host initialization to bootstrap.setup_host.init_host."""
    root_dir = repo_root()
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))
    from bootstrap.setup_host import init_host as _bootstrap_init_host

    return _bootstrap_init_host(
        target=target,
        host=host,
        apply=apply,
        dry_run=dry_run,
        toolkit_dir=toolkit_dir,
        full_index=full_index,
        profile=profile,
    )


def _resolve_workspace(explicit_root: Path | None) -> Path:
    if explicit_root is not None:
        return Path(explicit_root).resolve()
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        if (
            (candidate / "pyproject.toml").is_file()
            or (candidate / "manifests").is_dir()
            or (candidate / ".git").exists()
            or (candidate / ".brickai").is_dir()
        ):
            return candidate
    return cwd


def _emit(payload: dict[str, Any], use_json: bool, text: str | None = None, *, error: bool = False) -> None:
    if use_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    stream = sys.stderr if error else sys.stdout
    if text is not None:
        print(text, file=stream)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=stream)


def _parse_json_or_file(raw: str) -> Any:
    candidate = Path(raw)
    if candidate.is_file() and not candidate.is_symlink():
        return json.loads(candidate.read_text(encoding="utf-8"))
    return json.loads(raw)


def _collect_autofix_targets(target: Path, workspace: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if not target.is_dir():
        return []
    collected: list[Path] = []
    for current, dirs, files in os.walk(target, followlinks=False):
        rel_dir = Path(current).relative_to(workspace).as_posix()
        if rel_dir != "." and any(
            rel_dir.startswith(prefix.rstrip("/")) for prefix in ALWAYS_EXCLUDED_PREFIXES
        ):
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs if d not in ALWAYS_EXCLUDED_DIRS)
        for name in sorted(files):
            path = Path(current) / name
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() in AUTOFIX_SUPPORTED_EXTS:
                collected.append(path)
    return collected


def eval_gc(
    root: str | Path | None = None,
    *,
    max_age_days: float = 14.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Clean stale unpinned artifacts under evaluation/runs/ while keeping frozen baselines."""
    if max_age_days < 0:
        raise ValueError("max_age_days must be non-negative")
    workspace = _resolve_workspace(Path(root) if root is not None else None)
    runs_dir, _ = resolve_within_root(Path("evaluation") / "runs", workspace)
    if not runs_dir.is_dir():
        return {
            "ok": True,
            "runs_dir": str(runs_dir),
            "dry_run": dry_run,
            "max_age_days": max_age_days,
            "preserved": [],
            "removed": [],
        }

    now = time.time()
    cutoff_seconds = max(0.0, float(max_age_days)) * 86400.0
    preserved: list[str] = []
    removed: list[str] = []
    skipped_recent: list[str] = []

    for entry in sorted(runs_dir.iterdir(), key=lambda p: p.name):
        name = entry.name
        is_pinned = (
            name in PINNED_EVAL_RUNS
            or name.startswith("frozen")
            or (entry.is_dir() and ((entry / ".pin").exists() or (entry / ".pinned").exists()))
        )
        if is_pinned:
            preserved.append(name)
            continue
        if entry.is_symlink():
            preserved.append(name)
            continue

        age_seconds = max(0.0, now - entry.stat().st_mtime)
        if max_age_days > 0 and age_seconds < cutoff_seconds:
            skipped_recent.append(name)
            continue

        if not dry_run:
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        removed.append(name)

    return {
        "ok": True,
        "runs_dir": str(runs_dir),
        "dry_run": dry_run,
        "max_age_days": max_age_days,
        "preserved": preserved,
        "skipped_recent": skipped_recent,
        "removed": removed,
    }


def _delegate_optional_module(
    module_name: str,
    candidate_funcs: tuple[str, ...],
    kwargs: dict[str, Any],
    use_json: bool,
) -> int:
    try:
        mod = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name and (exc.name == module_name or module_name.startswith(exc.name + ".")):
            payload = {
                "ok": False,
                "code": "NOT_AVAILABLE",
                "module": module_name,
                "message": f"Optional module '{module_name}' is not installed in this checkout.",
            }
            _emit(payload, use_json, payload["message"], error=True)
            return 1
        raise

    for func_name in candidate_funcs:
        fn = getattr(mod, func_name, None)
        if callable(fn):
            sig = inspect.signature(fn)
            accepts_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
            filtered = (
                kwargs
                if accepts_var_kw
                else {k: v for k, v in kwargs.items() if k in sig.parameters and v is not None}
            )
            result = fn(**filtered)
            if isinstance(result, int):
                return result
            if isinstance(result, dict):
                result.setdefault("ok", True)
                _emit(result, use_json)
                return 0 if result.get("ok", True) else 1
            _emit({"ok": True, "result": result}, use_json)
            return 0

    payload = {
        "ok": False,
        "code": "NOT_AVAILABLE",
        "module": module_name,
        "message": f"Module '{module_name}' does not expose expected entrypoint ({', '.join(candidate_funcs)}).",
    }
    _emit(payload, use_json, payload["message"], error=True)
    return 1


def _cmd_init(args: argparse.Namespace, use_json: bool) -> int:
    res = init_host(
        target=args.target,
        host=args.host,
        apply=args.apply,
        dry_run=args.dry_run,
        toolkit_dir=args.toolkit_dir,
        full_index=args.full_index,
        profile=args.profile,
    )
    lines = [
        f"Target: {res['target']} (host={res['host']}, dry_run={res['dry_run']})",
        f"Host entry size: {res['entry_bytes']} bytes",
        f"Activated domain packs: {', '.join(res['activated_domain_packs'])}",
        "Planned files:",
    ]
    for item in res["planned_files"]:
        lines.append(f"  - {item['path']}: {item['action']} ({item['bytes']} bytes)")
    _emit(res, use_json, "\n".join(lines))
    return 0


def _cmd_mcp(args: argparse.Namespace, use_json: bool) -> int:
    if args.mcp_cmd == "serve":
        root = Path(args.root).resolve() if args.root is not None else None
        transport = getattr(args, "transport", "stdio")
        if transport == "sse":
            return serve_sse(host=args.host, port=args.port, root=root)
        return serve_stdio(root=root)
    return 2


def _cmd_doctor(args: argparse.Namespace, use_json: bool) -> int:
    workspace = Path(args.root).resolve() if args.root is not None else repo_root(Path.cwd())
    report = doctor_report(root=workspace)
    installed = [k for k, v in report["optional_tools"].items() if v["installed"]]
    missing = [k for k, v in report["optional_tools"].items() if not v["installed"]]
    lines = [
        f"BrickAITools doctor: {'OK' if report['ok'] else 'ISSUES'}",
        f"Python: {report['python']['version']} ({report['python']['executable']})",
        f"Manifests: ok={report['manifests']['ok']} ({report['manifests']['resource_count']} resources)",
        f"Memory DB: {report['memory_db']['status']} ({report['memory_db']['path']})",
        f"Installed tools: {', '.join(installed) if installed else 'none'}",
        f"Missing optional tools: {', '.join(missing) if missing else 'none'}",
    ]
    _emit(report, use_json, "\n".join(lines))
    return 0 if report["ok"] else 1


def _cmd_setup_tools(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    plan_res = setup_tools_plan(root=workspace)

    if not args.apply:
        lines = [
            f"BrickAITools setup-tools (os={plan_res['os']})",
            f"Installed: {', '.join(plan_res['installed']) if plan_res['installed'] else 'none'}",
            f"Missing: {', '.join(plan_res['missing']) if plan_res['missing'] else 'none'}",
        ]
        if plan_res["plan"]:
            lines.append("Install plan:")
            for item in plan_res["plan"]:
                lines.append(f"  - {item['tool']} ({item['manager']}): {item['command']}")
            lines.append("Run 'brickai setup-tools --apply' to execute validated install commands.")
        else:
            lines.append("All optional tools are already installed.")
        _emit(plan_res, use_json, "\n".join(lines))
        return 0

    for entry in plan_res.get("plan", []):
        for cmd in entry.get("commands", []):
            validate_command(cmd)

    executed: list[dict[str, Any]] = []
    all_ok = True
    is_windows = plan_res.get("os") == "windows"
    for entry in plan_res.get("plan", []):
        tool = entry["tool"]
        for cmd in entry.get("commands", []):
            validate_command(cmd)
            argv = shlex.split(cmd, posix=not is_windows)
            if not argv:
                continue
            exe = argv[0]
            exe_ok = Path(exe).is_file() if Path(exe).is_absolute() else (shutil.which(exe) is not None)
            if not exe_ok:
                executed.append(
                    {
                        "tool": tool,
                        "command": cmd,
                        "ok": False,
                        "returncode": None,
                        "stdout": "",
                        "stderr": f"Package manager '{exe}' not found on PATH.",
                    }
                )
                all_ok = False
                break
            proc = subprocess.run(
                argv,
                cwd=str(workspace),
                capture_output=True,
                text=True,
                check=False,
            )
            step_ok = proc.returncode == 0
            executed.append(
                {
                    "tool": tool,
                    "command": cmd,
                    "ok": step_ok,
                    "returncode": proc.returncode,
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                }
            )
            if not step_ok:
                all_ok = False
                break

    result = {
        **plan_res,
        "ok": all_ok,
        "applied": True,
        "executed": executed,
    }
    if not executed:
        text = "All optional tools are already installed; nothing to apply."
    else:
        lines = [f"BrickAITools setup-tools --apply: {'OK' if all_ok else 'ERRORS'}"]
        for step in executed:
            status = "OK" if step["ok"] else f"FAIL (rc={step['returncode']})"
            lines.append(f"  - [{status}] {step['tool']}: {step['command']}")
            if not step["ok"] and step["stderr"]:
                lines.append(f"    {step['stderr']}")
        text = "\n".join(lines)
    _emit(result, use_json, text, error=not all_ok)
    return 0 if all_ok else 1


def _cmd_build_manifests(args: argparse.Namespace, use_json: bool) -> int:
    workspace = Path(args.root).resolve() if args.root is not None else repo_root(Path.cwd())
    res = compile_manifests(root=workspace, check_only=args.check)
    mode = "Verified" if args.check else "Compiled"
    text = (
        f"{mode} {res['count']} resources from {len(res['files'])} files -> {res['bundle_path']}"
        if res["ok"]
        else "\n".join(f"FAIL: {issue}" for issue in res["issues"])
    )
    _emit(res, use_json, text, error=not res["ok"])
    return 0 if res["ok"] else 1


def _cmd_context(args: argparse.Namespace, use_json: bool) -> int:
    if args.context_cmd != "map":
        return 2
    if args.max_tokens < 1:
        raise ValueError("--max-tokens must be >= 1")
    workspace = Path(args.root).resolve() if args.root is not None else Path.cwd().resolve()
    target_files: list[str] | None = None
    if args.target_files:
        target_files = [str(resolve_within_root(item, workspace)[0]) for item in args.target_files]
    res = build_symbol_map(root=workspace, max_tokens=args.max_tokens, target_files=target_files)
    res.setdefault("ok", True)
    text = res["rendered"] or f"(no symbols extracted under {workspace})"
    _emit(res, use_json, text)
    return 0


def _cmd_memory(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    if args.memory_cmd == "record":
        rec = memory_record(
            kind=args.kind,
            title=args.title,
            content=args.content,
            scope=args.scope,
            tags=args.tags,
            source_url=args.source_url,
            ttl_days=args.ttl_days,
            root=workspace,
        )
        payload = {"ok": True, "action": "record", "record": rec}
        _emit(payload, use_json, f"Recorded memory {rec['id']} [{rec['kind']}]: {rec['title']}")
        return 0

    if args.memory_cmd == "query":
        query_text = args.query_opt if args.query_opt is not None else args.query_pos
        if not query_text:
            raise ValueError("query string is required")
        rows = memory_query(
            query=query_text,
            kind=args.kind,
            limit=args.limit,
            include_expired=args.include_expired,
            root=workspace,
        )
        payload = {"ok": True, "action": "query", "count": len(rows), "results": rows}
        lines = [f"Found {len(rows)} memory entries:"]
        for row in rows:
            lines.append(f"- [{row['kind']}] {row['title']} (id={row['id']})")
        _emit(payload, use_json, "\n".join(lines))
        return 0

    if args.memory_cmd == "design-dna":
        from brickai.core.memory import load_design_dna, save_design_dna

        g_root = getattr(args, "global_root", None)
        if args.save_json is not None:
            raw_cfg = str(args.save_json)
            if raw_cfg.lstrip().startswith("{"):
                profile = json.loads(raw_cfg)
            else:
                cfg_path, _ = resolve_within_root(raw_cfg, workspace)
                profile = json.loads(cfg_path.read_text(encoding="utf-8"))
            saved = save_design_dna(profile, global_root=g_root)
            payload = {"ok": True, "action": "save", "design_dna": saved}
            _emit(payload, use_json, json.dumps(payload, indent=2))
            return 0
        dna = load_design_dna(global_root=g_root)
        payload = {"ok": True, "action": "show", "found": dna is not None, "design_dna": dna}
        _emit(payload, use_json, json.dumps(payload, indent=2))
        return 0

    if args.memory_cmd == "sync":
        from brickai.core.memory import export_team_memory, import_team_memory

        g_root = getattr(args, "global_root", None)
        direction = args.direction
        if direction == "export":
            res = export_team_memory(
                out_path=args.file,
                root=workspace,
                global_root=g_root,
                include_global=not bool(args.local_only),
            )
        else:
            res = import_team_memory(
                in_path=args.file,
                root=workspace,
                global_root=g_root,
                target_global=bool(args.target_global),
            )
        _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", True))
        return 0 if res.get("ok", True) else 1

    if args.memory_cmd == "prune":
        res = memory_prune(root=workspace)
        payload = {"ok": True, "action": "prune", **res}
        _emit(payload, use_json, f"Pruned {res['deleted']} expired memory entries.")
        return 0

    return 2


def _cmd_scaffold(args: argparse.Namespace, use_json: bool) -> int:
    if args.list:
        scaffolds = list_scaffolds()
        payload = {"ok": True, "count": len(scaffolds), "scaffolds": scaffolds}
        lines = [f"- {item['id']}: {item['description']}" for item in scaffolds]
        _emit(payload, use_json, "\n".join(lines))
        return 0

    if not args.template_id:
        raise ValueError("Provide <template_id> or --list.")

    workspace = _resolve_workspace(args.root)
    config = _parse_json_or_file(args.config)
    if not isinstance(config, dict):
        raise ValueError("--config must decode to a JSON object")

    res = run_scaffold(
        template_id=args.template_id,
        config=config,
        out_dir=args.out_dir,
        dry_run=args.dry_run,
        root=workspace,
    )
    text = (
        f"Scaffold '{args.template_id}' ({'dry-run' if args.dry_run else 'written'}): {', '.join(res.get('files', []))}"
        if res.get("ok")
        else f"{res.get('code', 'ERROR')}: {res.get('message', '')}"
    )
    _emit(res, use_json, text, error=not res.get("ok"))
    return 0 if res.get("ok") else 1


def _cmd_patch(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    edits: list[dict[str, str]] | None = None
    if args.edits_json is not None:
        parsed_edits = _parse_json_or_file(args.edits_json)
        if not isinstance(parsed_edits, list):
            raise ValueError("--edits-json must decode to a list of edit objects")
        edits = parsed_edits
    elif args.search is not None:
        if args.mode == "ast_codemod" and args.old_symbol is None:
            edits = [{"pattern": args.search, "rewrite": args.replace or ""}]
        else:
            edits = [{"search": args.search, "replace": args.replace if args.replace is not None else ""}]

    res = apply_patch(
        file_path=args.file,
        edits=edits,
        mode=args.mode,
        full_content=args.full_content,
        force_full_rewrite=args.force_full_rewrite,
        dry_run=args.dry_run,
        run_autofix=not args.no_autofix,
        old_symbol=args.old_symbol,
        new_symbol=args.new_symbol,
        root=workspace,
    )
    text = (
        f"Patched {res['file']} (mode={res['mode']}, dry_run={res['dry_run']}, changed={res['changed']})"
        if res.get("ok")
        else f"{res.get('code', 'ERROR')}: {res.get('message', '')}"
    )
    _emit(res, use_json, text, error=not res.get("ok"))
    return 0 if res.get("ok") else 1


def _cmd_autofix(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    target, _ = resolve_within_root(args.path, workspace)
    files = _collect_autofix_targets(target, workspace)
    if not files:
        res = {"ok": True, "fixed_files": [], "tools_used": [], "remaining_errors": []}
    else:
        res = autofix_files(files, root=workspace)
    text = (
        f"Autofix {'OK' if res['ok'] else 'ERRORS'}: fixed={len(res['fixed_files'])}, tools={','.join(res['tools_used'])}"
    )
    _emit(res, use_json, text, error=not res["ok"])
    return 0 if res["ok"] else 1


def _cmd_audit(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    target, _ = resolve_within_root(args.path, workspace)
    res = audit_project(
        target,
        offline=not args.online_deps,
        history=args.history,
        osv_db=args.osv_db,
    )
    builtin_count = len(res.get("scanners", {}).get("builtin", {}).get("findings", []))
    text = f"Security audit status={res['status']} (builtin_findings={builtin_count})"
    failed = res["status"] in {"findings", "blocked"} or (args.strict and res["status"] != "clean")
    _emit(res, use_json, text, error=failed)
    return 1 if failed else 0


def _cmd_checkpoint(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    if args.checkpoint_cmd == "list":
        items = list_checkpoints(root=workspace)
        payload = {"ok": True, "action": "list", "count": len(items), "checkpoints": items}
        lines = [f"- {item['task_id']} [{item['status']}] ({item['updated_at']})" for item in items]
        _emit(payload, use_json, "\n".join(lines) if lines else "No checkpoints found.")
        return 0

    task_id = args.task_id_opt or args.task_id_pos
    if not task_id:
        raise ValueError("task_id is required")

    if args.checkpoint_cmd == "load":
        rec = load_checkpoint(task_id, root=workspace)
        payload = {"ok": True, "action": "load", "found": rec is not None, "checkpoint": rec}
        text = (
            f"Checkpoint {task_id}: status={rec['status']}, phase={rec['phase']}"
            if rec is not None
            else f"Checkpoint {task_id} not found."
        )
        _emit(payload, use_json, text, error=rec is None)
        return 0 if rec is not None else 1

    if args.checkpoint_cmd == "save":
        data: dict[str, Any] = {}
        if args.data is not None:
            loaded = _parse_json_or_file(args.data)
            if not isinstance(loaded, dict):
                raise ValueError("--data must decode to a JSON object")
            data.update(loaded)
        if args.spec_approved:
            data["spec_approved"] = True
        if args.spec_summary is not None:
            data["spec_summary"] = args.spec_summary
        if args.phase is not None:
            data["phase"] = args.phase
        if args.agent is not None:
            data["agent"] = args.agent
        if args.status is not None:
            data["status"] = args.status
        if args.next_step:
            data["next_steps"] = list(args.next_step)
        if args.artifact:
            data["artifacts"] = list(args.artifact)
        rec = save_checkpoint(task_id, data, root=workspace)
        payload = {"ok": True, "action": "save", "checkpoint": rec}
        _emit(payload, use_json, f"Saved checkpoint {rec['task_id']} [{rec['status']}]")
        return 0

    return 2


def _cmd_eval_gc(args: argparse.Namespace, use_json: bool) -> int:
    res = eval_gc(root=args.root, max_age_days=args.max_age_days, dry_run=args.dry_run)
    text = (
        f"eval-gc ({'dry-run' if res['dry_run'] else 'applied'}): "
        f"removed={len(res['removed'])}, preserved={len(res['preserved'])}"
    )
    _emit(res, use_json, text)
    return 0


def _cmd_ingest(args: argparse.Namespace, use_json: bool) -> int:
    workspace = _resolve_workspace(args.root)
    res = ingest_source(
        source=args.source,
        out_path=args.out,
        max_chars=args.max_chars,
        root=workspace,
    )
    summary = f"Ingested {res['source']} via {res['backend']} ({res['chars']} chars"
    if res.get("truncated"):
        summary += ", truncated"
    summary += ")"
    if res.get("out_path"):
        summary += f" -> {res['out_path']}"
    text = summary if res.get("out_path") else f"{summary}\n\n{res['markdown']}"
    _emit(res, use_json, text)
    return 0


def _cmd_ui(args: argparse.Namespace, use_json: bool) -> int:
    if isinstance(args.port, bool) or not (0 <= args.port <= 65535):
        raise ValueError("port must be an integer between 0 and 65535")
    if args.dump_html:
        html_doc = render_control_plane_html()
        payload = {"ok": True, "version": __version__, "html": html_doc}
        _emit(payload, use_json, html_doc)
        return 0
    workspace = _resolve_workspace(args.root)
    return serve_ui(
        host=args.host,
        port=args.port,
        open_browser=not bool(args.no_open),
        root=workspace,
    )


def _build_parser() -> argparse.ArgumentParser:
    json_parent = argparse.ArgumentParser(add_help=False)
    json_parent.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Emit structured JSON output.",
    )

    parser = argparse.ArgumentParser(
        prog="brickai",
        description="BrickAITools v3.0.0 — AI Engineering & Creative Studio OS",
        parents=[json_parent],
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = subparsers.add_parser("init", parents=[json_parent], help="Initialize host instructions, domain packs, and MCP config.")
    p_init.add_argument("--host", choices=("all", "claude", "codex", "gemini", "opencode"), default="all")
    p_init.add_argument("--dry-run", action="store_true", help="Print planned files and sizes without writing.")
    p_init.add_argument("--apply", action="store_true", help="Write host entries and MCP config files.")
    p_init.add_argument("--target", default=".", help="Target host project directory.")
    p_init.add_argument("--toolkit-dir", default=None, help="Optional BrickAITools path relative to target.")
    p_init.add_argument("--full-index", action="store_true", help="Use expanded host instruction index.")
    p_init.add_argument(
        "--profile",
        choices=("auto", "minimal", "fullstack", "creative", "ai-app"),
        default="auto",
        help="Domain pack activation profile (default: auto).",
    )

    # mcp
    p_mcp = subparsers.add_parser("mcp", parents=[json_parent], help="MCP stdio/SSE server commands.")
    mcp_sub = p_mcp.add_subparsers(dest="mcp_cmd", required=True)
    p_mcp_serve = mcp_sub.add_parser("serve", parents=[json_parent], help="Run JSON-RPC 2.0 MCP server over stdio or HTTP/SSE.")
    p_mcp_serve.add_argument("--transport", choices=("stdio", "sse"), default="stdio", help="MCP transport (default: stdio).")
    p_mcp_serve.add_argument("--host", default="127.0.0.1", help="Bind host for SSE transport (default: 127.0.0.1).")
    p_mcp_serve.add_argument("--port", type=int, default=8766, help="Bind port for SSE transport (default: 8766).")
    p_mcp_serve.add_argument("--root", type=Path, default=None, help="Workspace root confinement path.")

    # doctor
    p_doctor = subparsers.add_parser("doctor", parents=[json_parent], help="Run environment and repository health diagnostics.")
    p_doctor.add_argument("--root", type=Path, default=None)

    # setup-tools
    p_setup_tools = subparsers.add_parser(
        "setup-tools",
        parents=[json_parent],
        help="Show or apply OS-aware install plan for missing optional toolchain binaries.",
    )
    p_setup_tools.add_argument(
        "--apply",
        action="store_true",
        help="Execute validated install commands for missing optional binaries.",
    )
    p_setup_tools.add_argument("--root", type=Path, default=None)

    # build-manifests
    p_bm = subparsers.add_parser("build-manifests", parents=[json_parent], help="Compile or validate modular resource manifests.")
    p_bm.add_argument("--check", action="store_true", help="Verify bundled manifests are up to date without writing.")
    p_bm.add_argument("--root", type=Path, default=None)

    # context
    p_ctx = subparsers.add_parser("context", parents=[json_parent], help="AST and symbol-map context commands.")
    ctx_sub = p_ctx.add_subparsers(dest="context_cmd", required=True)
    p_ctx_map = ctx_sub.add_parser("map", parents=[json_parent], help="Build prioritized token-budgeted symbol map.")
    p_ctx_map.add_argument("--max-tokens", type=int, default=4000)
    p_ctx_map.add_argument("--target-files", nargs="*", default=None)
    p_ctx_map.add_argument("--root", type=Path, default=None)

    # memory
    p_mem = subparsers.add_parser("memory", parents=[json_parent], help="Local SQLite FTS5 memory commands.")
    mem_sub = p_mem.add_subparsers(dest="memory_cmd", required=True)

    p_mem_rec = mem_sub.add_parser("record", parents=[json_parent], help="Record a memory entry.")
    p_mem_rec.add_argument("--kind", required=True, choices=sorted(VALID_KINDS))
    p_mem_rec.add_argument("--title", required=True)
    p_mem_rec.add_argument("--content", required=True)
    p_mem_rec.add_argument("--scope", default="global")
    p_mem_rec.add_argument("--tags", default=None)
    p_mem_rec.add_argument("--source-url", default=None)
    p_mem_rec.add_argument("--ttl-days", type=float, default=None)
    p_mem_rec.add_argument("--root", type=Path, default=None)

    p_mem_qry = mem_sub.add_parser("query", parents=[json_parent], help="Query memory entries via FTS5 BM25.")
    p_mem_qry.add_argument("query_pos", nargs="?", default=None, help="Search query string.")
    p_mem_qry.add_argument("--query", dest="query_opt", default=None, help="Search query string.")
    p_mem_qry.add_argument("--kind", default=None, choices=sorted(VALID_KINDS))
    p_mem_qry.add_argument("--limit", type=int, default=5)
    p_mem_qry.add_argument("--include-expired", action="store_true")
    p_mem_qry.add_argument("--root", type=Path, default=None)

    p_mem_prune = mem_sub.add_parser("prune", parents=[json_parent], help="Prune expired memory entries.")
    p_mem_prune.add_argument("--root", type=Path, default=None)

    p_mem_dna = mem_sub.add_parser("design-dna", parents=[json_parent], help="Save or show global Design-DNA preferences.")
    p_mem_dna.add_argument("--save-json", default=None, help="JSON string or path to Design-DNA profile.")
    p_mem_dna.add_argument("--show", action="store_true", help="Show current global Design-DNA.")
    p_mem_dna.add_argument("--global-root", type=Path, default=None)
    p_mem_dna.add_argument("--root", type=Path, default=None)

    p_mem_sync = mem_sub.add_parser("sync", parents=[json_parent], help="Export or import team memory JSON bundle.")
    p_mem_sync.add_argument("direction", choices=("export", "import"))
    p_mem_sync.add_argument("--file", default=".brickai/team_memory.json")
    p_mem_sync.add_argument("--local-only", action="store_true")
    p_mem_sync.add_argument("--target-global", action="store_true")
    p_mem_sync.add_argument("--global-root", type=Path, default=None)
    p_mem_sync.add_argument("--root", type=Path, default=None)

    # scaffold
    p_scaf = subparsers.add_parser("scaffold", parents=[json_parent], help="Generate project/component boilerplate from templates.")
    p_scaf.add_argument("template_id", nargs="?", default=None)
    p_scaf.add_argument("--list", action="store_true", help="List available scaffold templates.")
    p_scaf.add_argument("--config", default="{}", help="JSON config string or path to JSON file.")
    p_scaf.add_argument("--out-dir", default=".", help="Output directory within workspace.")
    p_scaf.add_argument("--dry-run", action="store_true")
    p_scaf.add_argument("--root", type=Path, default=None)

    # patch
    p_patch = subparsers.add_parser("patch", parents=[json_parent], help="Apply surgical edits or AST codemods.")
    p_patch.add_argument("--file", required=True, help="Target file path inside workspace.")
    p_patch.add_argument("--search", default=None)
    p_patch.add_argument("--replace", default=None)
    p_patch.add_argument("--edits-json", default=None, help="JSON list or file of edit objects.")
    p_patch.add_argument("--full-content", default=None)
    p_patch.add_argument("--force-full-rewrite", action="store_true")
    p_patch.add_argument("--dry-run", action="store_true")
    p_patch.add_argument("--no-autofix", action="store_true")
    p_patch.add_argument("--mode", choices=("search_replace", "ast_codemod"), default="search_replace")
    p_patch.add_argument("--old-symbol", default=None)
    p_patch.add_argument("--new-symbol", default=None)
    p_patch.add_argument("--root", type=Path, default=None)

    # autofix
    p_fix = subparsers.add_parser("autofix", parents=[json_parent], help="Format and syntax-check files.")
    p_fix.add_argument("--path", default=".")
    p_fix.add_argument("--root", type=Path, default=None)

    # audit
    p_audit = subparsers.add_parser("audit", parents=[json_parent], help="Run read-only security scan.")
    p_audit.add_argument("--path", default=".")
    p_audit.add_argument("--history", action="store_true")
    p_audit.add_argument("--online-deps", action="store_true")
    p_audit.add_argument("--osv-db", default=None)
    p_audit.add_argument("--strict", action="store_true", help="Require all external scanners to complete cleanly.")
    p_audit.add_argument("--root", type=Path, default=None)

    # web-build
    p_wb = subparsers.add_parser("web-build", parents=[json_parent], help="Build web studio output (Phase 3).")
    p_wb.add_argument("--spec", default=None)
    p_wb.add_argument("--out-dir", default=".")
    p_wb.add_argument("--dry-run", action="store_true")
    p_wb.add_argument("--root", type=Path, default=None)

    # web-verify
    p_wv = subparsers.add_parser("web-verify", parents=[json_parent], help="Verify web UI via Playwright (Phase 3).")
    p_wv.add_argument("--url", default=None)
    p_wv.add_argument("--path", default=".")
    p_wv.add_argument("--out-dir", default=None)
    p_wv.add_argument("--root", type=Path, default=None)

    # web-extract
    p_we = subparsers.add_parser(
        "web-extract",
        parents=[json_parent],
        help="Extract design tokens from a URL or local HTML/CSS source.",
    )
    p_we.add_argument("--source", default=None)
    p_we.add_argument("--name", default=None)
    p_we.add_argument("--out-dir", default=None)
    p_we.add_argument("--root", type=Path, default=None)

    # deck
    p_deck = subparsers.add_parser("deck", parents=[json_parent], help="Presentation deck studio commands (Phase 4).")
    deck_sub = p_deck.add_subparsers(dest="deck_cmd", required=True)
    for action in ("init", "build", "verify", "export"):
        p_d = deck_sub.add_parser(action, parents=[json_parent])
        if action == "export":
            p_d.add_argument("target", nargs="?", default=None)
            p_d.add_argument("--format", choices=("pptx", "pdf", "html"), default="pptx")
        p_d.add_argument("--manifest", default=None)
        p_d.add_argument("--out-dir", default=None if action == "export" else ".")
        p_d.add_argument("--engine", choices=("slidev", "reveal", "marp"), default=None)
        p_d.add_argument("--title", default=None)
        p_d.add_argument("--root", type=Path, default=None)

    # video
    p_video = subparsers.add_parser(
        "video",
        parents=[json_parent],
        help="Config-driven video studio commands (Hyperframes, Motion Canvas, Manim).",
    )
    video_sub = p_video.add_subparsers(dest="video_cmd", required=True)
    for action in ("init", "build", "verify", "render", "voiceover"):
        p_v = video_sub.add_parser(action, parents=[json_parent])
        p_v.add_argument("target", nargs="?", default=None)
        p_v.add_argument("--manifest", default=None)
        p_v.add_argument("--out-dir", default=None if action in ("render", "voiceover") else ".")
        if action == "voiceover":
            p_v.add_argument(
                "--provider",
                choices=("auto", "kokoro", "piper", "say", "espeak-ng"),
                default="auto",
            )
            p_v.add_argument("--voice", default=None)
            p_v.add_argument("--no-sync", action="store_true")
        else:
            p_v.add_argument("--engine", choices=("hyperframes", "motion-canvas", "manim"), default=None)
            p_v.add_argument("--title", default=None)
            p_v.add_argument("--max-iterations", type=int, default=3)
        p_v.add_argument("--root", type=Path, default=None)

    # workflow
    p_wf = subparsers.add_parser("workflow", parents=[json_parent], help="Workflow execution commands.")
    wf_sub = p_wf.add_subparsers(dest="workflow_cmd", required=True)
    p_wf_run = wf_sub.add_parser("run", parents=[json_parent], help="Run a workflow YAML specification.")
    p_wf_run.add_argument("workflow_file", help="Path to workflow YAML file.")
    p_wf_run.add_argument("--task-id", default=None, help="Optional checkpoint task_id for Spec-Gate verification.")
    p_wf_run.add_argument("--dry-run", action="store_true")
    p_wf_run.add_argument("--root", type=Path, default=None)

    p_wf_par = wf_sub.add_parser("parallel", parents=[json_parent], help="Run or dry-run parallel git worktree tasks.")
    p_wf_par.add_argument("--tasks", required=True, help="JSON array string or path to tasks JSON file.")
    p_wf_par.add_argument("--max-workers", type=int, default=4)
    p_wf_par.add_argument("--dry-run", action="store_true")
    p_wf_par.add_argument("--root", type=Path, default=None)

    # checkpoint
    p_cp = subparsers.add_parser("checkpoint", parents=[json_parent], help="Manage task checkpoints.")
    cp_sub = p_cp.add_subparsers(dest="checkpoint_cmd", required=True)

    p_cp_save = cp_sub.add_parser("save", parents=[json_parent])
    p_cp_save.add_argument("task_id_pos", nargs="?", default=None)
    p_cp_save.add_argument("--task-id", dest="task_id_opt", default=None)
    p_cp_save.add_argument("--spec-approved", action="store_true")
    p_cp_save.add_argument("--spec-summary", default=None)
    p_cp_save.add_argument("--phase", default=None)
    p_cp_save.add_argument("--agent", default=None)
    p_cp_save.add_argument("--status", choices=("in_progress", "blocked", "completed"), default=None)
    p_cp_save.add_argument("--next-step", action="append", default=[])
    p_cp_save.add_argument("--artifact", action="append", default=[])
    p_cp_save.add_argument("--data", default=None, help="JSON object or path to JSON file.")
    p_cp_save.add_argument("--root", type=Path, default=None)

    p_cp_load = cp_sub.add_parser("load", parents=[json_parent])
    p_cp_load.add_argument("task_id_pos", nargs="?", default=None)
    p_cp_load.add_argument("--task-id", dest="task_id_opt", default=None)
    p_cp_load.add_argument("--root", type=Path, default=None)

    p_cp_list = cp_sub.add_parser("list", parents=[json_parent])
    p_cp_list.add_argument("--root", type=Path, default=None)

    # eval-gc
    p_egc = subparsers.add_parser("eval-gc", parents=[json_parent], help="Clean stale unpinned evaluation/runs artifacts.")
    p_egc.add_argument("--max-age-days", type=float, default=14.0)
    p_egc.add_argument("--dry-run", action="store_true")
    p_egc.add_argument("--root", type=Path, default=None)

    # ingest
    p_ingest = subparsers.add_parser(
        "ingest",
        parents=[json_parent],
        help="Ingest a public http(s) URL or local document into secret-redacted Markdown.",
    )
    p_ingest.add_argument("source", help="Public http(s) URL or local file path within workspace.")
    p_ingest.add_argument("--out", default=None, help="Optional output .md file path inside workspace.")
    p_ingest.add_argument("--max-chars", type=int, default=24000, help="Maximum output Markdown characters.")
    p_ingest.add_argument("--root", type=Path, default=None)

    # ui
    p_ui = subparsers.add_parser(
        "ui",
        parents=[json_parent],
        help="Launch the local Web UI Control Plane server or dump its self-contained HTML.",
    )
    p_ui.add_argument("--host", default="127.0.0.1", help="Host interface to bind (default: 127.0.0.1).")
    p_ui.add_argument("--port", type=int, default=8765, help="Port to bind (default: 8765).")
    p_ui.add_argument("--no-open", action="store_true", help="Do not open a browser window automatically.")
    p_ui.add_argument("--dump-html", action="store_true", help="Print Control Plane HTML and exit 0.")
    p_ui.add_argument("--root", type=Path, default=None, help="Workspace root directory.")

    p_preview = subparsers.add_parser(
        "preview",
        parents=[json_parent],
        help="Serve a built studio directory with hot-reload.",
    )
    p_preview.add_argument("directory", help="Built studio directory (e.g. ./dist, ./deck, ./video).")
    p_preview.add_argument("--host", default="127.0.0.1")
    p_preview.add_argument("--port", type=int, default=4173)
    p_preview.add_argument("--manifest", default=None, help="Optional manifest path to watch.")
    p_preview.add_argument("--no-open", action="store_true", help="Do not open a browser automatically.")
    p_preview.add_argument("--dump-script", action="store_true", help="Print hot-reload script snippet and exit 0.")
    p_preview.add_argument("--root", type=Path, default=None)

    p_deploy = subparsers.add_parser(
        "deploy",
        parents=[json_parent],
        help="Run deploy security preflight and generate platform configs.",
    )
    p_deploy.add_argument("platform", choices=("cloudflare", "vercel", "docker", "fly"))
    p_deploy.add_argument("--target", default=".")
    p_deploy.add_argument("--name", default=None, help="Optional project name.")
    p_deploy.add_argument("--dry-run", action="store_true")
    p_deploy.add_argument("--apply", action="store_true")
    p_deploy.add_argument("--root", type=Path, default=None)

    p_bridge = subparsers.add_parser(
        "bridge",
        parents=[json_parent],
        help="Figma design-token and Blender GLB asset bridges.",
    )
    bridge_sub = p_bridge.add_subparsers(dest="bridge_cmd", required=True)
    p_bf = bridge_sub.add_parser("figma", parents=[json_parent], help="Import Figma/DTCG tokens into a preset.")
    p_bf.add_argument("--source", required=True, help="Path to Figma/DTCG JSON file.")
    p_bf.add_argument("--name", default="figma-theme")
    p_bf.add_argument("--out-dir", default=None)
    p_bf.add_argument("--root", type=Path, default=None)

    p_bb = bridge_sub.add_parser("blender", parents=[json_parent], help="Attach a Blender .glb asset to a manifest.")
    p_bb.add_argument("--manifest", required=True, help="Path to site.manifest.json or video.manifest.json.")
    p_bb.add_argument("--glb", required=True, help="Path to .glb asset file.")
    p_bb.add_argument("--scene", default=None, help="Optional scene name.")
    p_bb.add_argument("--root", type=Path, default=None)

    p_bf_mcp = bridge_sub.add_parser("figma-mcp", parents=[json_parent], help="Sync talk-to-figma-mcp payload into a preset.")
    p_bf_mcp.add_argument("--source", required=True, help="Path to Figma MCP JSON response file.")
    p_bf_mcp.add_argument("--name", default="figma-mcp-theme")
    p_bf_mcp.add_argument("--out-dir", default=None)
    p_bf_mcp.add_argument("--root", type=Path, default=None)

    p_bb_scr = bridge_sub.add_parser("blender-script", parents=[json_parent], help="Generate a bpy GLB export script for blender-mcp.")
    p_bb_scr.add_argument("--prompt", required=True, help="3D scene description.")
    p_bb_scr.add_argument("--out-glb", required=True, help="Target .glb path.")
    p_bb_scr.add_argument("--out-script", default=None, help="Optional output .py path.")
    p_bb_scr.add_argument("--root", type=Path, default=None)

    p_new = subparsers.add_parser(
        "new",
        parents=[json_parent],
        help="Create a new project from a starter template.",
    )
    p_new.add_argument(
        "template",
        choices=("saas-fullstack", "creative-landing", "deck-keynote", "video-explainer", "ai-rag-app"),
    )
    p_new.add_argument("target_dir", help="Target directory for the new project.")
    p_new.add_argument("--name", default=None)
    p_new.add_argument("--dry-run", action="store_true")
    p_new.add_argument("--root", type=Path, default=None)

    p_review = subparsers.add_parser(
        "review",
        parents=[json_parent],
        help="Run multi-agent specialist PR/diff review across 5 engineering and studio roles.",
    )
    p_review.add_argument("--pr", type=int, default=None, help="GitHub PR number to review via gh CLI.")
    p_review.add_argument("--base", default="HEAD~1", help="Base git ref for diff (default: HEAD~1).")
    p_review.add_argument("--head", default="HEAD", help="Head git ref for diff (default: HEAD).")
    p_review.add_argument("--post", action="store_true", help="Post review summary comment to PR via gh CLI.")
    p_review.add_argument("--cross-model", default=None, choices=("claude", "codex", "gemini", "opencode"), help="Run independent cross-model adversarial review via external CLI.")
    p_review.add_argument("--reviewer-model", default=None, help="Explicit model ID for cross-model reviewer.")
    p_review.add_argument("--exclude-family", default=None, help="Reject reviewer matching this model family (e.g. claude, gpt, gemini).")
    p_review.add_argument("--spec", type=Path, default=None, help="Optional spec.md path to include in cross-model review.")
    p_review.add_argument("--root", type=Path, default=None)

    p_hooks = subparsers.add_parser("hooks", parents=[json_parent], help="Install or run BrickAITools Git pre-commit guard hooks.")
    hooks_sub = p_hooks.add_subparsers(dest="hooks_cmd", required=True)
    p_hooks_inst = hooks_sub.add_parser("install", parents=[json_parent], help="Install pre-commit hook into .git/hooks/pre-commit.")
    p_hooks_inst.add_argument("--force", action="store_true", help="Overwrite existing non-BrickAI pre-commit hook.")
    p_hooks_inst.add_argument("--root", type=Path, default=None)
    p_hooks_run = hooks_sub.add_parser("run", parents=[json_parent], help="Run pre-commit Immutability Guard, PR reviewer, and instruction budget checks.")
    p_hooks_run.add_argument("--strict-budget", action="store_true", help="Fail if root AGENTS.md/CLAUDE.md exceeds 150 lines.")
    p_hooks_run.add_argument("--root", type=Path, default=None)

    p_sandbox = subparsers.add_parser("sandbox", parents=[json_parent], help="Run a command inside an ephemeral Docker/Podman container or temporary git worktree.")
    p_sandbox.add_argument("sandbox_command", metavar="command", help="Shell command to run inside the sandbox.")
    p_sandbox.add_argument("--backend", default="auto", choices=("auto", "docker", "podman", "worktree"))
    p_sandbox.add_argument("--image", default="python:3.11-slim")
    p_sandbox.add_argument("--allow-network", action="store_true")
    p_sandbox.add_argument("--read-only", action="store_true")
    p_sandbox.add_argument("--timeout", type=int, default=120)
    p_sandbox.add_argument("--dry-run", action="store_true")
    p_sandbox.add_argument("--root", type=Path, default=None)

    p_kpi = subparsers.add_parser("kpi", parents=[json_parent], help="Compute Staff-Engineer quality KPIs from Git history and checkpoints.")
    p_kpi.add_argument("--commits", type=int, default=50, help="Number of recent commits to analyze (default: 50).")
    p_kpi.add_argument("--root", type=Path, default=None)

    p_spec = subparsers.add_parser("spec", parents=[json_parent], help="Generate Spec-Driven CONTRACT.md, todo.md, interview questions, and Spec-Gate checkpoint.")
    p_spec.add_argument("task_id", help="Task identifier (^[a-zA-Z0-9_-]+$).")
    p_spec.add_argument("goal", help="Observable behavior goal.")
    p_spec.add_argument("--tier", default="standard", choices=("low", "standard", "high"))
    p_spec.add_argument("--non-goal", action="append", default=[], dest="non_goals")
    p_spec.add_argument("--reuse", action="append", default=[], dest="reuse_modules")
    p_spec.add_argument("--lock-test", action="append", default=[], dest="locked_test_paths")
    p_spec.add_argument("--allow-scope", action="append", default=[], dest="allowed_write_scope")
    p_spec.add_argument("--spec-approved", action="store_true")
    p_spec.add_argument("--root", type=Path, default=None)

    p_design = subparsers.add_parser("design", parents=[json_parent], help="Design Mode v3.1 Art Direction and 3D brief generator.")
    design_sub = p_design.add_subparsers(dest="design_cmd", required=True)
    p_db = design_sub.add_parser("brief", parents=[json_parent], help="Analyze project and generate DESIGN_BRIEF.md with A/B directions and 2026 3D/motion spec.")
    p_db.add_argument("project_name", help="Project or brand name.")
    p_db.add_argument("project_description", help="Domain, product, and goals description.")
    p_db.add_argument("--audience", default="")
    p_db.add_argument("--3d", action="store_true", dest="wants_3d")
    p_db.add_argument("--preset", default=None)
    p_db.add_argument("--out", default=None)
    p_db.add_argument("--root", type=Path, default=None)

    p_launch = subparsers.add_parser(
        "launch",
        parents=[json_parent],
        help="End-to-end turnkey project launcher: brief/URL -> app + web + deck + video.",
    )
    p_launch.add_argument("source", help="Brief text, markdown/PDF file path, or URL.")
    p_launch.add_argument("--out-dir", default="dist/launch", help="Output directory (default: dist/launch).")
    p_launch.add_argument("--name", default=None, help="Optional project name override.")
    p_launch.add_argument("--dry-run", action="store_true", help="Plan deliverables without writing files.")
    p_launch.add_argument("--root", type=Path, default=None)

    from brickai.devops.cli_cmd import register_devops_parser

    register_devops_parser(subparsers, json_parent)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    use_json = bool(getattr(args, "json", False))

    try:
        cmd = args.command
        if cmd == "init":
            return _cmd_init(args, use_json)
        if cmd == "mcp":
            return _cmd_mcp(args, use_json)
        if cmd == "doctor":
            return _cmd_doctor(args, use_json)
        if cmd == "setup-tools":
            return _cmd_setup_tools(args, use_json)
        if cmd == "build-manifests":
            return _cmd_build_manifests(args, use_json)
        if cmd == "context":
            return _cmd_context(args, use_json)
        if cmd == "memory":
            return _cmd_memory(args, use_json)
        if cmd == "scaffold":
            return _cmd_scaffold(args, use_json)
        if cmd == "patch":
            return _cmd_patch(args, use_json)
        if cmd == "autofix":
            return _cmd_autofix(args, use_json)
        if cmd == "audit":
            return _cmd_audit(args, use_json)
        if cmd == "web-build":
            workspace = _resolve_workspace(args.root)
            return _delegate_optional_module(
                "brickai.studios.web_builder",
                ("build_web", "run_build", "main"),
                {"spec": args.spec, "out_dir": args.out_dir, "dry_run": args.dry_run, "root": workspace},
                use_json,
            )
        if cmd == "web-verify":
            workspace = _resolve_workspace(args.root)
            return _delegate_optional_module(
                "brickai.studios.web_auditor",
                ("verify_web_ui", "main"),
                {"url": args.url, "path": args.path, "out_dir": args.out_dir, "root": workspace},
                use_json,
            )
        if cmd == "web-extract":
            workspace = _resolve_workspace(args.root)
            return _delegate_optional_module(
                "brickai.studios.web_builder",
                ("extract_design_tokens", "main"),
                {
                    "source": args.source,
                    "name": args.name,
                    "out_dir": args.out_dir,
                    "root": workspace,
                },
                use_json,
            )
        if cmd == "deck":
            workspace = _resolve_workspace(args.root)
            action_map = {
                "init": ("init_deck", "run_deck", "main"),
                "build": ("build_deck", "run_deck", "main"),
                "verify": ("verify_deck", "run_deck", "main"),
                "export": ("export_deck", "run_deck", "main"),
            }
            deck_kwargs: dict[str, Any] = {
                "action": args.deck_cmd,
                "manifest": args.manifest,
                "manifest_path": args.manifest,
                "out_dir": args.out_dir,
                "engine": args.engine,
                "title": args.title,
                "root": workspace,
            }
            if args.deck_cmd == "export":
                target_arg = getattr(args, "target", None) or args.manifest
                if target_arg is not None:
                    deck_kwargs["target_dir_or_manifest"] = target_arg
                else:
                    deck_kwargs["target_dir_or_manifest"] = args.out_dir or "."
                    deck_kwargs["out_dir"] = None
                deck_kwargs["fmt"] = args.format
            return _delegate_optional_module(
                "brickai.studios.deck_builder",
                action_map[args.deck_cmd],
                deck_kwargs,
                use_json,
            )
        if cmd == "video":
            workspace = _resolve_workspace(args.root)
            action_map = {
                "init": ("init_video", "main"),
                "build": ("build_video", "main"),
                "verify": ("verify_video", "main"),
                "render": ("render_video", "main"),
                "voiceover": ("synthesize_voiceover", "main"),
            }
            manifest_arg = args.target or args.manifest
            effective_out_dir = (
                args.target
                if args.video_cmd == "init" and args.target is not None and args.out_dir == "."
                else args.out_dir
            )
            video_kwargs: dict[str, Any] = {
                "action": args.video_cmd,
                "out_dir": effective_out_dir,
                "engine": getattr(args, "engine", None),
                "title": getattr(args, "title", None),
                "root": workspace,
            }
            if args.video_cmd == "build":
                video_kwargs["manifest"] = manifest_arg
                video_kwargs["manifest_path"] = manifest_arg
            elif args.video_cmd == "verify":
                video_kwargs["target_dir_or_manifest"] = manifest_arg
                video_kwargs["max_iterations"] = args.max_iterations
            elif args.video_cmd == "render":
                if manifest_arg is not None:
                    video_kwargs["target_dir_or_manifest"] = manifest_arg
                else:
                    video_kwargs["target_dir_or_manifest"] = args.out_dir or "."
                    video_kwargs["out_dir"] = None
            elif args.video_cmd == "voiceover":
                video_kwargs["manifest_path_or_dict"] = (
                    manifest_arg if manifest_arg is not None else (args.out_dir or ".")
                )
                video_kwargs["auto_sync"] = not bool(args.no_sync)
                video_kwargs["provider"] = args.provider
                video_kwargs["voice"] = args.voice
            return _delegate_optional_module(
                "brickai.studios.video_builder",
                action_map[args.video_cmd],
                video_kwargs,
                use_json,
            )
        if cmd == "workflow":
            workspace = _resolve_workspace(args.root)
            if args.workflow_cmd == "parallel":
                from brickai.core.workflow_engine import run_parallel_worktrees

                raw_tasks = str(args.tasks)
                if raw_tasks.lstrip().startswith("["):
                    tasks = json.loads(raw_tasks)
                else:
                    tasks_path, _ = resolve_within_root(raw_tasks, workspace)
                    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
                res = run_parallel_worktrees(
                    tasks,
                    root=workspace,
                    dry_run=bool(args.dry_run),
                    max_workers=args.max_workers,
                )
                _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
                return 0 if res.get("ok", False) else 1
            safe_wf, _ = resolve_within_root(args.workflow_file, workspace)
            if not safe_wf.is_file() and not Path(args.workflow_file).is_absolute():
                tk_wf, _ = resolve_within_root(args.workflow_file, repo_root())
                if tk_wf.is_file():
                    safe_wf = tk_wf
            return _delegate_optional_module(
                "brickai.core.workflow_engine",
                ("run_workflow", "execute_workflow", "main"),
                {
                    "workflow_path": safe_wf,
                    "path": safe_wf,
                    "task_id": args.task_id,
                    "dry_run": args.dry_run,
                    "root": workspace,
                },
                use_json,
            )
        if cmd == "checkpoint":
            return _cmd_checkpoint(args, use_json)
        if cmd == "eval-gc":
            return _cmd_eval_gc(args, use_json)
        if cmd == "ingest":
            return _cmd_ingest(args, use_json)
        if cmd == "ui":
            return _cmd_ui(args, use_json)
        if cmd == "preview":
            workspace = _resolve_workspace(args.root)
            if args.dump_script:
                from brickai.preview_server import inject_hot_reload_script

                snippet = inject_hot_reload_script("")
                _emit({"ok": True, "script": snippet}, use_json, snippet)
                return 0
            from brickai.preview_server import serve_preview

            return int(
                serve_preview(
                    args.directory,
                    host=args.host,
                    port=args.port,
                    open_browser=not bool(args.no_open),
                    manifest_path=args.manifest,
                    root=workspace,
                )
            )
        if cmd == "deploy":
            from brickai.core.deployer import deploy_preflight

            workspace = _resolve_workspace(args.root)
            res = deploy_preflight(
                args.platform,
                target=args.target,
                apply=bool(args.apply),
                dry_run=bool(args.dry_run),
                project_name=args.name,
                root=workspace,
            )
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "new":
            from brickai.core.starter import create_project

            workspace = _resolve_workspace(args.root) if args.root is not None else None
            res = create_project(
                args.template,
                args.target_dir,
                name=args.name,
                dry_run=bool(args.dry_run),
                root=workspace,
            )
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "review":
            from brickai.core.pr_reviewer import collect_diff, cross_model_review, review_pr

            workspace = _resolve_workspace(args.root)
            res = review_pr(
                base=args.base,
                head=args.head,
                pr_number=args.pr,
                post=bool(args.post),
                root=workspace,
            )
            if args.cross_model:
                diff_info = collect_diff(base=args.base, head=args.head, pr_number=args.pr, root=workspace)
                spec_text = args.spec.read_text(encoding="utf-8", errors="ignore") if args.spec and args.spec.is_file() else ""
                cm = cross_model_review(
                    diff_info.get("diff", ""),
                    reviewer_agent=args.cross_model,
                    reviewer_model=args.reviewer_model,
                    exclude_family=args.exclude_family,
                    spec_text=spec_text,
                    root=workspace,
                )
                res["cross_model_review"] = cm
                if not cm.get("ok"):
                    res["ok"] = False
            _emit(res, use_json, res.get("markdown", json.dumps(res, indent=2)), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "hooks":
            from brickai.core.hooks import install_git_hooks, run_pre_commit_checks

            workspace = _resolve_workspace(args.root)
            if args.hooks_cmd == "install":
                res = install_git_hooks(root=workspace, force=bool(args.force))
            else:
                res = run_pre_commit_checks(root=workspace, strict_budget=bool(args.strict_budget))
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "sandbox":
            from brickai.core.sandbox import run_in_sandbox

            workspace = _resolve_workspace(args.root)
            res = run_in_sandbox(
                args.sandbox_command,
                root=workspace,
                backend=args.backend,
                image=args.image,
                allow_network=bool(args.allow_network),
                read_only_workspace=bool(args.read_only),
                timeout=args.timeout,
                dry_run=bool(args.dry_run),
            )
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "kpi":
            from brickai.core.kpi import compute_kpi_report

            workspace = _resolve_workspace(args.root)
            res = compute_kpi_report(root=workspace, commit_limit=args.commits)
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "spec":
            from brickai.core.spec_builder import init_spec_package

            workspace = _resolve_workspace(args.root)
            res = init_spec_package(
                args.task_id,
                args.goal,
                tier=args.tier,
                non_goals=args.non_goals,
                reuse_modules=args.reuse_modules,
                locked_test_paths=args.locked_test_paths,
                allowed_write_scope=args.allowed_write_scope,
                spec_approved=bool(args.spec_approved),
                root=workspace,
            )
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "design":
            from brickai.core.design_director import generate_design_brief

            workspace = _resolve_workspace(args.root)
            res = generate_design_brief(
                args.project_name,
                args.project_description,
                audience=args.audience,
                wants_3d=bool(args.wants_3d),
                preferred_preset=args.preset,
                out_path=args.out,
                root=workspace,
            )
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "launch":
            from brickai.core.launcher import launch_project

            workspace = _resolve_workspace(args.root)
            res = launch_project(
                args.source,
                args.out_dir,
                name=args.name,
                dry_run=bool(args.dry_run),
                root=workspace,
            )
            _emit(res, use_json, res.get("report_markdown", json.dumps(res, indent=2)), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "bridge":
            from brickai.studios.asset_bridges import (
                attach_blender_glb,
                generate_blender_export_script,
                import_figma_tokens,
                sync_figma_mcp_variables,
            )

            workspace = _resolve_workspace(args.root)
            if args.bridge_cmd == "figma":
                res = import_figma_tokens(
                    args.source,
                    name=args.name,
                    out_dir=args.out_dir,
                    root=workspace,
                )
            elif args.bridge_cmd == "figma-mcp":
                res = sync_figma_mcp_variables(
                    args.source,
                    name=args.name,
                    out_dir=args.out_dir,
                    root=workspace,
                )
            elif args.bridge_cmd == "blender-script":
                res = generate_blender_export_script(
                    args.prompt,
                    args.out_glb,
                    script_out_path=args.out_script,
                    root=workspace,
                )
            else:
                res = attach_blender_glb(
                    args.manifest,
                    args.glb,
                    scene_name=args.scene,
                    root=workspace,
                )
            _emit(res, use_json, json.dumps(res, indent=2), error=not res.get("ok", False))
            return 0 if res.get("ok", False) else 1
        if cmd == "devops":
            from brickai.devops.cli_cmd import run_devops_cli

            workspace = _resolve_workspace(getattr(args, "root", None))
            payload, text, code = run_devops_cli(args, workspace)
            _emit(payload, use_json, text, error=(code != 0))
            return code
    except PolicyViolation as exc:
        payload = {
            "ok": False,
            "code": exc.code,
            "message": exc.message,
            "remediation": exc.remediation,
        }
        _emit(payload, use_json, str(exc), error=True)
        return 1
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as exc:
        payload = {"ok": False, "code": "CLI_ERROR", "message": str(exc)}
        _emit(payload, use_json, f"ERROR: {exc}", error=True)
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
