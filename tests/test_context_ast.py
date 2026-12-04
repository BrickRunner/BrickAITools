"""Unit tests for brickai.core.context_ast."""

from __future__ import annotations

from pathlib import Path

from brickai.core.context_ast import build_symbol_map, extract_symbols
from brickai.core.paths import repo_root


def test_extract_python_symbols_and_line_ranges(tmp_path: Path) -> None:
    py_file = tmp_path / "sample.py"
    py_file.write_text(
        "\n".join(
            [
                "import os",
                "from pathlib import Path as P",
                "",
                "class Service(Base):",
                "    def run(self, x: int) -> str:",
                "        def inner(y):",
                "            return y",
                "        return str(inner(x))",
                "",
                "async def fetch_data(url: str) -> dict:",
                "    return {'url': url}",
            ]
        ),
        encoding="utf-8",
    )

    symbols = extract_symbols(py_file)
    by_name = {(s["kind"], s["name"]): s for s in symbols}

    assert by_name[("import", "os")]["start_line"] == 1
    assert by_name[("import", "os")]["signature"] == "import os"
    assert by_name[("import", "pathlib")]["start_line"] == 2
    assert by_name[("import", "pathlib")]["signature"] == "from pathlib import Path as P"

    cls_sym = by_name[("class", "Service")]
    assert cls_sym["start_line"] == 4
    assert cls_sym["end_line"] == 8
    assert cls_sym["signature"] == "class Service(Base)"

    method_sym = by_name[("def", "run")]
    assert method_sym["start_line"] == 5
    assert method_sym["end_line"] == 8
    assert method_sym["signature"] == "def run(self, x: int) -> str"

    nested_sym = by_name[("def", "inner")]
    assert nested_sym["start_line"] == 6
    assert nested_sym["end_line"] == 7

    async_sym = by_name[("async def", "fetch_data")]
    assert async_sym["start_line"] == 10
    assert async_sym["end_line"] == 11
    assert async_sym["signature"] == "async def fetch_data(url: str) -> dict"


def test_extract_python_syntax_error_returns_empty(tmp_path: Path) -> None:
    bad_file = tmp_path / "broken.py"
    bad_file.write_text("def broken(:\n    pass\n", encoding="utf-8")
    assert extract_symbols(bad_file) == []


def test_extract_multilang_regex_fallback(tmp_path: Path) -> None:
    tsx = tmp_path / "Widget.tsx"
    tsx.write_text(
        "\n".join(
            [
                "export interface WidgetProps {",
                "  title: string;",
                "}",
                "export function WidgetCard(props: WidgetProps) {",
                "  return <div>{props.title}</div>;",
                "}",
                "router.get('/health', (req, res) => {",
                "  res.send('ok');",
                "});",
            ]
        ),
        encoding="utf-8",
    )
    tsx_syms = extract_symbols(tsx)
    assert any(s["kind"] == "interface" and s["name"] == "WidgetProps" and s["start_line"] == 1 and s["end_line"] == 3 for s in tsx_syms)
    assert any(s["kind"] == "component" and s["name"] == "WidgetCard" and s["start_line"] == 4 and s["end_line"] == 6 for s in tsx_syms)
    assert any(s["kind"] == "route" and s["name"] == "GET /health" and s["start_line"] == 7 and s["end_line"] == 9 for s in tsx_syms)

    go_file = tmp_path / "main.go"
    go_file.write_text(
        "type Config struct {\n  Port int\n}\nfunc StartServer(cfg Config) {\n}\n",
        encoding="utf-8",
    )
    go_syms = extract_symbols(go_file)
    assert [(s["kind"], s["name"], s["start_line"], s["end_line"]) for s in go_syms] == [
        ("struct", "Config", 1, 3),
        ("function", "StartServer", 4, 5),
    ]

    rs_file = tmp_path / "lib.rs"
    rs_file.write_text(
        "pub struct Engine {\n  id: u32,\n}\npub async fn run_engine() {\n}\n",
        encoding="utf-8",
    )
    rs_syms = extract_symbols(rs_file)
    assert [(s["kind"], s["name"], s["start_line"], s["end_line"]) for s in rs_syms] == [
        ("struct", "Engine", 1, 3),
        ("function", "run_engine", 4, 5),
    ]

    sql_file = tmp_path / "schema.sql"
    sql_file.write_text(
        "CREATE TABLE IF NOT EXISTS users (\n  id TEXT PRIMARY KEY\n);\n",
        encoding="utf-8",
    )
    sql_syms = extract_symbols(sql_file)
    assert [(s["kind"], s["name"], s["start_line"], s["end_line"]) for s in sql_syms] == [
        ("table", "users", 1, 3),
    ]


def test_build_symbol_map_exclusions_priority_and_budget(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("ignored_dir/\n*.gen.py\n", encoding="utf-8")

    # Excluded files
    for rel in (
        "node_modules/pkg/index.js",
        ".venv/lib/site.py",
        "dist/bundle.js",
        ".git/hooks/pre.py",
        "__pycache__/mod.py",
        ".brickai/cache.py",
        "evaluation/runs/run1/eval.py",
        "ignored_dir/secret.py",
        "auto.gen.py",
    ):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("def excluded():\n    pass\n", encoding="utf-8")

    # Included files across priority tiers
    files = {
        "tests/test_app.py": "def test_one():\n    assert True\n",
        "lib/helper.py": "def help_me():\n    return 1\n",
        "src/engine.py": "class Engine:\n    def tick(self):\n        pass\n",
        "main.py": "def main():\n    return 0\n",
    }
    for rel, content in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    result = build_symbol_map(root=tmp_path, max_tokens=4000)
    paths = [item["path"] for item in result["files"]]
    assert paths == ["main.py", "src/engine.py", "lib/helper.py", "tests/test_app.py"]
    assert result["total_files"] == 4
    assert result["included_files"] == 4
    assert result["estimated_tokens"] <= 4000

    tight = build_symbol_map(root=tmp_path, max_tokens=20)
    assert tight["estimated_tokens"] <= 20
    assert tight["included_files"] < tight["total_files"]


def test_build_symbol_map_token_reduction_on_brickai_core() -> None:
    root = repo_root()
    core_files = sorted((root / "brickai" / "core").glob("*.py"))
    raw_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in core_files)
    raw_tokens = max(1, len(raw_text) // 4)

    rel_targets = [p.relative_to(root).as_posix() for p in core_files]
    result = build_symbol_map(root=root, max_tokens=20000, target_files=rel_targets)

    assert result["included_files"] == len(core_files)
    reduction = 1.0 - (result["estimated_tokens"] / raw_tokens)
    assert reduction >= 0.40, f"Expected >= 40% token reduction, got {reduction:.2%}"
