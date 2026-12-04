#!/usr/bin/env python3
"""Read-only, opt-in security scan with secret-safe summaries.

External scanners are never installed by this module. Their raw output is kept
inside a temporary directory and is not copied into the JSON report.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "tools/security/semgrep-local.yml"
GITLEAKS_CONFIG = ROOT / "tools/security/gitleaks-default.toml"
TOOLS = ("gitleaks", "semgrep", "osv-scanner")
MAX_OUTPUT = 8 * 1024 * 1024
SOURCE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}


def _outside_symlinks(root):
    found = []
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in dirs + files:
            path = Path(current) / name
            if path.is_symlink():
                try:
                    if not path.resolve(strict=True).is_relative_to(root):
                        found.append(str(path.relative_to(root)))
                except (OSError, RuntimeError):
                    found.append(str(path.relative_to(root)))
    return found[:20]


def _source_files(root):
    files = set()
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            path = Path(current) / name
            if path.suffix.lower() in SOURCE_EXTENSIONS and path.is_file() and not path.is_symlink():
                files.add(path.resolve())
    return files


def _custom_requirements(root):
    paths = []
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            path = Path(current) / name
            if (name.startswith("requirements") and name.endswith(".txt") and
                    name != "requirements.txt" and path.is_file() and not path.is_symlink()):
                paths.append(path.resolve())
    return sorted(paths)[:100]


def _invoke(argv, cwd, env, temp, timeout=120):
    out, err = temp / "stdout", temp / "stderr"
    with out.open("wb") as stdout, err.open("wb") as stderr:
        try:
            result = subprocess.run(argv, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                                    stdout=stdout, stderr=stderr, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return None, None, "timeout"
        except OSError:
            return None, None, "launch_error"
    if out.stat().st_size > MAX_OUTPUT or err.stat().st_size > MAX_OUTPUT:
        return result.returncode, None, "output_too_large"
    return result.returncode, out.read_text(encoding="utf-8", errors="replace"), None


def _env(temp, root, db=None):
    # Avoid handing the scanner unrelated process credentials or cloud settings.
    env = {key: os.environ[key] for key in ("LANG", "LC_ALL", "SYSTEMROOT", "WINDIR") if key in os.environ}
    safe_path = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        path = Path(entry)
        if path.is_absolute() and not path.resolve(strict=False).is_relative_to(root):
            safe_path.append(entry)
    env["PATH"] = os.pathsep.join(safe_path)
    env["HOME"] = str(temp)
    env["TMPDIR"] = str(temp)
    env["SEMGREP_SEND_METRICS"] = "off"
    env["SEMGREP_ENABLE_VERSION_CHECK"] = "0"
    if db:
        env["OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY"] = str(db)
    return env


def _safe_path(value, root):
    try:
        path = Path(value)
        absolute = path if path.is_absolute() else root / path
        resolved = absolute.resolve(strict=False)
        if resolved.is_relative_to(root):
            label = str(resolved.relative_to(root))
            if len(label) <= 240 and all(32 <= ord(char) < 127 for char in label):
                return label
            return "<unusual-path>"
    except (OSError, TypeError, ValueError):
        pass
    return "<outside-project>"


def _safe_label(value, limit=120):
    text = str(value)
    if (len(text) <= limit and re.fullmatch(r"[A-Za-z0-9_.:/@+-]+", text) and
            not re.search(r"[A-Za-z0-9]{32,}", text)):
        return text
    return "<untrusted-label>"


def _semgrep_rule_id(value):
    label = str(value)
    if ".brickaitools." in label:
        label = "brickaitools." + label.rsplit(".brickaitools.", 1)[1]
    return _safe_label(label)


def _gitleaks(binary, root, temp, env, history):
    report = temp / "gitleaks.json"
    mode = "git" if history else "dir"
    argv = [binary, mode, "--config", str(GITLEAKS_CONFIG),
            "--gitleaks-ignore-path", str(temp), "--redact=100",
            "--ignore-gitleaks-allow", "--no-banner", "--report-format", "json",
            "--report-path", str(report), str(root)]
    code, _, error = _invoke(argv, temp, env, temp)
    if error:
        return {"status": "error", "reason": error, "findings": []}
    if code not in {0, 1}:
        return {"status": "error", "reason": "scanner_exit_{}".format(code), "findings": []}
    if not report.is_file():
        if code == 0:
            return {"status": "clean", "findings": []}
        return {"status": "error", "reason": "no_report", "findings": []}
    if report.stat().st_size > MAX_OUTPUT:
        return {"status": "error", "reason": "output_too_large", "findings": []}
    try:
        raw = json.loads(report.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("invalid report")
    except (OSError, UnicodeError, ValueError):
        return {"status": "error", "reason": "invalid_report", "findings": []}
    findings = [{"rule": _safe_label(row.get("RuleID", "secret")),
                 "path": _safe_path(row.get("File"), root),
                 "line": row.get("StartLine") if isinstance(row.get("StartLine"), int) else None}
                for row in raw if isinstance(row, dict)]
    if code == 1 and not findings:
        return {"status": "error", "reason": "exit_without_findings", "findings": []}
    return {"status": "findings" if findings else "clean", "findings": findings}


def _semgrep(binary, root, temp, env):
    base = [binary, "scan", "--config", str(RULES), "--metrics=off",
            "--disable-version-check", "--json"]

    def run(targets):
        code, output, error = _invoke(base + [str(target) for target in targets], temp, env, temp)
        if error:
            return None, None, error
        if code != 0:
            return None, None, "scanner_exit_{}".format(code)
        try:
            raw = json.loads(output)
            rows = raw["results"]
            paths = raw.get("paths", {}).get("scanned", [])
            if not isinstance(rows, list) or not isinstance(paths, list) or raw.get("errors"):
                raise ValueError("invalid report")
        except (TypeError, ValueError, KeyError):
            return None, None, "invalid_report"
        scanned = set()
        for value in paths:
            if isinstance(value, str):
                path = Path(value)
                scanned.add((path if path.is_absolute() else root / path).resolve(strict=False))
        return rows, scanned, None

    rows, scanned_paths, failure = run([root])
    if failure:
        return {"status": "error", "reason": failure, "findings": []}
    expected = _source_files(root)
    missing = sorted(expected - scanned_paths)
    if len(missing) <= 500:
        for start in range(0, len(missing), 50):
            extra, extra_paths, failure = run(missing[start:start + 50])
            if failure:
                break
            rows.extend(extra)
            scanned_paths.update(extra_paths)
    findings = [{"rule": _semgrep_rule_id(row.get("check_id", "rule")),
                 "path": _safe_path(row.get("path"), root),
                 "line": row.get("start", {}).get("line") if isinstance(row.get("start"), dict) else None,
                 "severity": _safe_label(row.get("extra", {}).get("severity", "UNKNOWN"), 20)
                 if isinstance(row.get("extra"), dict) else "UNKNOWN"}
                for row in rows if isinstance(row, dict)]
    if not scanned_paths and not expected:
        return {"status": "not_applicable", "reason": "no_source_files_scanned", "findings": []}
    skipped_count = len(expected - scanned_paths)
    if skipped_count and not findings:
        return {"status": "incomplete", "reason": failure or "source_files_skipped",
                "scanned_files": len(scanned_paths), "skipped_source_files": skipped_count,
                "findings": []}
    return {"status": "findings" if findings else "clean", "scanned_files": len(scanned_paths),
            "skipped_source_files": skipped_count, "coverage_complete": not skipped_count,
            "reason": failure if failure else None, "findings": findings}


def _osv(binary, root, temp, env, offline):
    config = temp / "osv-empty.toml"
    config.write_text("# Ignore project-supplied suppressions.\n", encoding="utf-8")
    argv = [binary, "scan", "source", "--format=json", "--all-packages", "--no-resolve",
            "--config", str(config), "-r"]
    for path in _custom_requirements(root):
        argv += ["--lockfile", "requirements.txt:" + str(path)]
    if offline:
        argv.append("--offline")
    argv.append(str(root))
    code, output, error = _invoke(argv, temp, env, temp)
    if error:
        return {"status": "error", "reason": error, "findings": []}
    if code == 128:
        return {"status": "not_applicable", "reason": "no_packages_found", "findings": []}
    if code not in {0, 1}:
        return {"status": "error", "reason": "scanner_exit_{}".format(code), "findings": []}
    try:
        raw = json.loads(output)
        rows = raw.get("results", [])
        if not isinstance(rows, list):
            raise ValueError("invalid report")
    except (TypeError, ValueError):
        return {"status": "error", "reason": "invalid_report", "findings": []}
    findings = []
    packages_seen = 0
    for result in rows:
        if not isinstance(result, dict):
            continue
        source = result.get("source", {})
        source_path = _safe_path(source.get("path"), root) if isinstance(source, dict) else "<unknown>"
        for entry in result.get("packages", []):
            if not isinstance(entry, dict):
                continue
            packages_seen += 1
            package = entry.get("package", {})
            for vuln in entry.get("vulnerabilities", []):
                if isinstance(vuln, dict):
                    findings.append({"id": _safe_label(vuln.get("id", "unknown")),
                                     "package": _safe_label(package.get("name", "unknown"))
                                     if isinstance(package, dict) else "unknown",
                                     "source": source_path})
    if code == 1 and not findings:
        return {"status": "error", "reason": "exit_without_findings", "findings": []}
    if not packages_seen:
        return {"status": "not_applicable", "reason": "no_packages_found", "findings": []}
    return {"status": "findings" if findings else "clean", "scanned_packages": packages_seen,
            "findings": findings}


def scan_project(project, *, offline=True, history=False, osv_db=None, binaries=None):
    root_input = Path(project)
    if root_input.is_symlink() or not root_input.is_dir():
        raise ValueError("project must be an existing non-symlink directory")
    root = root_input.resolve()
    links = _outside_symlinks(root)
    if links:
        return {"project": str(root), "status": "blocked", "reason": "symlink_outside_project",
                "paths": links, "scanners": {}}
    if history and ((root / ".git").is_symlink() or not (root / ".git").is_dir()):
        raise ValueError("--history requires a Git repository")
    found = {name: shutil.which(name) for name in TOOLS} if binaries is None else binaries
    results = {}
    with tempfile.TemporaryDirectory(prefix="brickaitools-security-") as dirname:
        temp = Path(dirname)
        env = _env(temp, root, osv_db)
        for name in TOOLS:
            binary = found.get(name)
            if not binary:
                results[name] = {"status": "not_installed", "findings": []}
                continue
            resolved_binary = Path(binary).resolve(strict=False)
            if not resolved_binary.is_file() or resolved_binary.is_relative_to(root):
                results[name] = {"status": "blocked", "reason": "untrusted_executable_path", "findings": []}
                continue
            work = temp / name
            work.mkdir(mode=0o700)
            if name == "gitleaks":
                results[name] = _gitleaks(str(resolved_binary), root, work, env, history)
            elif name == "semgrep":
                results[name] = _semgrep(str(resolved_binary), root, work, env)
            else:
                results[name] = _osv(str(resolved_binary), root, work, env, offline)
    states = {result["status"] for result in results.values()}
    incomplete = bool(states & {"error", "not_installed", "blocked", "not_applicable", "incomplete"}) or any(
        result.get("coverage_complete") is False for result in results.values())
    status = "findings" if "findings" in states else "incomplete" if incomplete else "clean"
    return {"project": str(root), "status": status, "offline": offline,
            "complete": not incomplete, "history_scanned": history, "scanners": results,
            "note": "A clean static scan does not establish that a project cannot be compromised."}


_BUILTIN_SECRET_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{35}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)


def builtin_scan(project):
    """Built-in Python AST + regex fallback scanner when external binaries are absent."""
    import ast as _ast

    root = Path(project).resolve()
    findings = []
    scanned = 0
    skip_dirs = {".git", "node_modules", ".venv", "dist", "__pycache__", ".brickai", "evaluation"}
    for path in root.rglob("*"):
        if not path.is_file() or any(part in skip_dirs for part in path.relative_to(root).parts):
            continue
        if path.suffix not in {".py", ".js", ".ts", ".tsx", ".json", ".yml", ".yaml", ".env", ".toml"}:
            continue
        scanned += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        for idx, line in enumerate(text.splitlines(), 1):
            if _BUILTIN_SECRET_RE.search(line):
                findings.append({"rule": "builtin.hardcoded-secret", "path": rel, "line": idx, "severity": "HIGH"})
        if path.suffix == ".py":
            try:
                tree = _ast.parse(text, filename=rel)
            except SyntaxError:
                continue
            for node in _ast.walk(tree):
                if isinstance(node, _ast.Call):
                    func_name = ""
                    if isinstance(node.func, _ast.Name):
                        func_name = node.func.id
                    elif isinstance(node.func, _ast.Attribute):
                        owner = getattr(node.func.value, "id", "")
                        func_name = f"{owner}.{node.func.attr}" if owner else node.func.attr
                    if func_name in {"eval", "exec"}:
                        findings.append({"rule": f"builtin.unsafe-{func_name}", "path": rel, "line": node.lineno, "severity": "MEDIUM"})
                    elif func_name in {"pickle.load", "pickle.loads"}:
                        findings.append({"rule": "builtin.unsafe-pickle", "path": rel, "line": node.lineno, "severity": "HIGH"})
                    elif func_name == "yaml.load":
                        has_safe_loader = any(kw.arg == "Loader" for kw in node.keywords)
                        if not has_safe_loader:
                            findings.append({"rule": "builtin.unsafe-yaml-load", "path": rel, "line": node.lineno, "severity": "MEDIUM"})
                    for kw in node.keywords:
                        if kw.arg == "shell" and isinstance(kw.value, _ast.Constant) and kw.value.value is True:
                            findings.append({"rule": "builtin.subprocess-shell-true", "path": rel, "line": node.lineno, "severity": "HIGH"})
    return {
        "status": "findings" if findings else "clean",
        "scanned_files": scanned,
        "findings": findings,
    }


def audit_project(project, *, offline=True, history=False, osv_db=None, binaries=None):
    """Run external security toolchain plus built-in Python AST/regex fallback."""
    report = scan_project(project, offline=offline, history=history, osv_db=osv_db, binaries=binaries)
    if report.get("status") != "blocked":
        report["scanners"]["builtin"] = builtin_scan(project)
        if report["scanners"]["builtin"]["status"] == "findings":
            report["status"] = "findings"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="project directory to inspect")
    parser.add_argument("--history", action="store_true", help="also search Git history for secrets")
    parser.add_argument("--online-deps", action="store_true", help="allow OSV dependency queries over network")
    parser.add_argument("--osv-db", help="local OSV database cache directory")
    args = parser.parse_args()
    try:
        result = scan_project(args.project, offline=not args.online_deps,
                              history=args.history, osv_db=args.osv_db)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "clean" else 1


if __name__ == "__main__":
    raise SystemExit(main())
