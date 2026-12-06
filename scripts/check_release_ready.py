#!/usr/bin/env python3
"""Verify BrickAITools PyPI, npm, Homebrew, and manifest release readiness."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[.-][0-9A-Za-z.-]+)?$")


def _strip_toml_comment(line: str) -> str:
    in_quote: str | None = None
    escaped = False
    out: list[str] = []
    for ch in line:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if in_quote == '"' and ch == "\\":
            out.append(ch)
            escaped = True
            continue
        if ch in ('"', "'"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            out.append(ch)
            continue
        if ch == "#" and in_quote is None:
            break
        out.append(ch)
    return "".join(out).strip()


def _split_toml_items(inner: str) -> list[str]:
    """Split top-level comma-separated items respecting quotes and nested brackets."""
    items: list[str] = []
    depth = 0
    in_quote: str | None = None
    escaped = False
    buf: list[str] = []
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_quote == '"' and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch in ('"', "'"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            buf.append(ch)
            continue
        if in_quote is None:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == "," and depth == 0:
                token = "".join(buf).strip()
                if token:
                    items.append(token)
                buf = []
                continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _parse_toml_value(raw: str) -> Any:
    val = raw.strip()
    if not val:
        return ""
    if val in ("true", "false"):
        return val == "true"
    if re.fullmatch(r"[+-]?\d+", val):
        return int(val)
    if re.fullmatch(r"[+-]?\d+\.\d+", val):
        return float(val)
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        if val.startswith('"'):
            return json.loads(val)
        return val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        return [_parse_toml_value(item) for item in _split_toml_items(inner)] if inner else []
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        result: dict[str, Any] = {}
        if not inner:
            return result
        for part in _split_toml_items(inner):
            if "=" in part:
                k, v = part.split("=", 1)
                result[k.strip().strip("\"'")] = _parse_toml_value(v)
        return result
    return val


def _fallback_parse_toml(text: str) -> dict[str, Any]:
    """Minimal zero-dependency TOML subset parser for Python 3.9/3.10 fallback."""
    root_doc: dict[str, Any] = {}
    current_table: dict[str, Any] = root_doc
    pending = ""

    for raw_line in text.splitlines():
        cleaned = _strip_toml_comment(raw_line)
        if not cleaned:
            continue
        if pending:
            pending = f"{pending} {cleaned}".strip()
            if pending.count("[") <= pending.count("]") and pending.count("{") <= pending.count("}"):
                key, value_raw = pending.split("=", 1)
                current_table[key.strip().strip("\"'")] = _parse_toml_value(value_raw)
                pending = ""
            continue
        if cleaned.startswith("[") and cleaned.endswith("]"):
            section = cleaned[1:-1].strip()
            target = root_doc
            for part in section.split("."):
                part = part.strip().strip("\"'")
                target = target.setdefault(part, {})
            current_table = target
            continue
        if "=" in cleaned:
            key, value_raw = cleaned.split("=", 1)
            val_stripped = value_raw.strip()
            if val_stripped.count("[") > val_stripped.count("]") or val_stripped.count("{") > val_stripped.count("}"):
                pending = cleaned
            else:
                current_table[key.strip().strip("\"'")] = _parse_toml_value(val_stripped)
    return root_doc


def _load_toml(path: Path) -> dict[str, Any]:
    raw_bytes = path.read_bytes()
    try:
        import tomllib  # type: ignore[import-not-found]

        return tomllib.loads(raw_bytes.decode("utf-8"))
    except ImportError:
        pass
    try:
        import tomli  # type: ignore[import-not-found]

        return tomli.loads(raw_bytes.decode("utf-8"))
    except ImportError:
        pass
    return _fallback_parse_toml(raw_bytes.decode("utf-8"))


def check_release_ready(root: Path | None = None) -> dict[str, Any]:
    """Run all release readiness checks and return structured diagnostics."""
    repo = (root or Path(__file__).resolve().parents[1]).resolve()
    issues: list[str] = []
    checks: dict[str, Any] = {}

    pyproject_path = repo / "pyproject.toml"
    init_path = repo / "brickai" / "__init__.py"
    npm_pkg_path = repo / "packages" / "create-brickai" / "package.json"
    npm_readme_path = repo / "packages" / "create-brickai" / "README.md"
    npm_bin_path = repo / "packages" / "create-brickai" / "bin" / "create-brickai.mjs"
    formula_path = repo / "Formula" / "brickai.rb"

    # 1. pyproject.toml metadata
    py_version: str | None = None
    if not pyproject_path.is_file():
        issues.append("missing pyproject.toml")
    else:
        pyproject = _load_toml(pyproject_path)
        project = pyproject.get("project", {})
        if not isinstance(project, dict):
            issues.append("pyproject.toml missing [project] table")
            project = {}

        if project.get("name") != "brickai":
            issues.append(f"pyproject.toml project.name must be 'brickai', got {project.get('name')!r}")

        raw_ver = project.get("version")
        if not isinstance(raw_ver, str) or not SEMVER_RE.fullmatch(raw_ver):
            issues.append(f"pyproject.toml invalid project.version: {raw_ver!r}")
        else:
            py_version = raw_ver

        for req_field in ("description", "readme", "requires-python", "license"):
            val = project.get(req_field)
            if not val:
                issues.append(f"pyproject.toml missing project.{req_field}")

        readme_rel = project.get("readme")
        if isinstance(readme_rel, str) and not (repo / readme_rel).is_file():
            issues.append(f"pyproject.toml readme file not found: {readme_rel}")

        authors = project.get("authors")
        if not isinstance(authors, list) or not authors:
            issues.append("pyproject.toml missing non-empty project.authors")

        keywords = project.get("keywords")
        if not isinstance(keywords, list) or not keywords or not all(isinstance(k, str) and k.strip() for k in keywords):
            issues.append("pyproject.toml missing non-empty project.keywords")

        classifiers = project.get("classifiers")
        if (
            not isinstance(classifiers, list)
            or not classifiers
            or not all(isinstance(c, str) and c.strip() for c in classifiers)
        ):
            issues.append("pyproject.toml missing non-empty project.classifiers")

        urls = project.get("urls")
        if not isinstance(urls, dict):
            issues.append("pyproject.toml missing [project.urls]")
        else:
            for url_key in ("Homepage", "Repository", "Issues"):
                url_val = urls.get(url_key)
                if not isinstance(url_val, str) or not url_val.startswith("https://"):
                    issues.append(f"pyproject.toml [project.urls].{url_key} must be an https:// URL")

        checks["pyproject"] = {
            "version": py_version,
            "authors": bool(authors),
            "keywords": len(keywords) if isinstance(keywords, list) else 0,
            "classifiers": len(classifiers) if isinstance(classifiers, list) else 0,
            "urls": sorted(urls.keys()) if isinstance(urls, dict) else [],
        }

    # 2. brickai/__init__.py version alignment
    init_version: str | None = None
    if not init_path.is_file():
        issues.append("missing brickai/__init__.py")
    else:
        init_text = init_path.read_text(encoding="utf-8")
        m_init = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', init_text, re.MULTILINE)
        if not m_init:
            issues.append("brickai/__init__.py missing __version__")
        else:
            init_version = m_init.group(1)
            if py_version and init_version != py_version:
                issues.append(
                    f"version mismatch: brickai/__init__.py ({init_version}) != pyproject.toml ({py_version})"
                )
    checks["brickai_init_version"] = init_version

    # 3. packages/create-brickai/package.json + README.md + bin wrapper
    npm_version: str | None = None
    if not npm_pkg_path.is_file():
        issues.append("missing packages/create-brickai/package.json")
    else:
        try:
            npm_pkg = json.loads(npm_pkg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(f"invalid packages/create-brickai/package.json: {exc}")
            npm_pkg = {}

        if npm_pkg.get("name") != "create-brickai":
            issues.append(f"package.json name must be 'create-brickai', got {npm_pkg.get('name')!r}")

        npm_ver_raw = npm_pkg.get("version")
        if not isinstance(npm_ver_raw, str) or not SEMVER_RE.fullmatch(npm_ver_raw):
            issues.append(f"package.json invalid version: {npm_ver_raw!r}")
        else:
            npm_version = npm_ver_raw
            if py_version and npm_version != py_version:
                issues.append(
                    f"version mismatch: package.json ({npm_version}) != pyproject.toml ({py_version})"
                )

        if not isinstance(npm_pkg.get("description"), str) or not npm_pkg["description"].strip():
            issues.append("package.json missing non-empty description")
        if npm_pkg.get("license") != "MIT":
            issues.append(f"package.json license must be 'MIT', got {npm_pkg.get('license')!r}")

        npm_keywords = npm_pkg.get("keywords")
        if not isinstance(npm_keywords, list) or not npm_keywords:
            issues.append("package.json missing non-empty keywords")

        repo_meta = npm_pkg.get("repository")
        has_repo = isinstance(repo_meta, str) and bool(repo_meta.strip())
        if isinstance(repo_meta, dict):
            has_repo = isinstance(repo_meta.get("url"), str) and bool(repo_meta["url"].strip())
        if not has_repo:
            issues.append("package.json missing repository metadata")

    if not npm_readme_path.is_file() or not npm_readme_path.read_text(encoding="utf-8").strip():
        issues.append("missing or empty packages/create-brickai/README.md")

    bin_version: str | None = None
    if not npm_bin_path.is_file():
        issues.append("missing packages/create-brickai/bin/create-brickai.mjs")
    else:
        bin_text = npm_bin_path.read_text(encoding="utf-8")
        m_bin = re.search(r'^const\s+VERSION\s*=\s*["\']([^"\']+)["\']', bin_text, re.MULTILINE)
        if not m_bin:
            issues.append("create-brickai.mjs missing VERSION constant")
        else:
            bin_version = m_bin.group(1)
            if npm_version and bin_version != npm_version:
                issues.append(
                    f"version mismatch: create-brickai.mjs ({bin_version}) != package.json ({npm_version})"
                )

    checks["npm"] = {
        "version": npm_version,
        "bin_version": bin_version,
        "readme_exists": npm_readme_path.is_file(),
    }

    # 4. Formula/brickai.rb version alignment
    formula_url_version: str | None = None
    formula_test_version: str | None = None
    if not formula_path.is_file():
        issues.append("missing Formula/brickai.rb")
    else:
        formula_text = formula_path.read_text(encoding="utf-8")
        m_url = re.search(r'url\s+"https://[^"]+/v(\d+\.\d+\.\d+(?:[.-][0-9A-Za-z.-]+)?)\.tar\.gz"', formula_text)
        if not m_url:
            issues.append("Formula/brickai.rb missing versioned release tarball url")
        else:
            formula_url_version = m_url.group(1)
            if py_version and formula_url_version != py_version:
                issues.append(
                    f"version mismatch: Formula/brickai.rb url ({formula_url_version}) != pyproject.toml ({py_version})"
                )

        m_test = re.search(r'assert_match\s+"brickai\s+([^"]+)"', formula_text)
        if not m_test:
            issues.append("Formula/brickai.rb missing test assertion for 'brickai <version>'")
        else:
            formula_test_version = m_test.group(1)
            if py_version and formula_test_version != py_version:
                issues.append(
                    f"version mismatch: Formula/brickai.rb test ({formula_test_version}) != pyproject.toml ({py_version})"
                )

        if 'license "MIT"' not in formula_text:
            issues.append("Formula/brickai.rb missing MIT license declaration")

        ruby_bin = shutil.which("ruby")
        if ruby_bin is not None:
            ruby_proc = subprocess.run(
                [ruby_bin, "-c", str(formula_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if ruby_proc.returncode != 0:
                issues.append(f"Formula/brickai.rb syntax error: {ruby_proc.stderr.strip()}")

    checks["homebrew"] = {
        "url_version": formula_url_version,
        "test_version": formula_test_version,
    }

    # 5. manifest_compiler --check
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{repo}{os.pathsep}{existing_pp}" if existing_pp else str(repo)
    mc_proc = subprocess.run(
        [sys.executable, "-m", "brickai.core.manifest_compiler", "--check", "--root", str(repo)],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if mc_proc.returncode != 0:
        detail = mc_proc.stderr.strip() or mc_proc.stdout.strip() or f"exit {mc_proc.returncode}"
        issues.append(f"manifest_compiler --check failed: {detail}")
    checks["manifest_compiler"] = {
        "ok": mc_proc.returncode == 0,
        "output": mc_proc.stdout.strip(),
    }

    return {
        "ok": len(issues) == 0,
        "version": py_version,
        "root": str(repo),
        "checks": checks,
        "issues": issues,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify BrickAITools release readiness.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root path override.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    report = check_release_ready(args.root)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        if report["ok"]:
            print(
                f"OK: BrickAITools v{report['version']} release readiness verified "
                f"(pyproject.toml, __init__.py, create-brickai, Formula/brickai.rb, manifest_compiler --check)"
            )
        else:
            for issue in report["issues"]:
                print(f"FAIL: {issue}", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
