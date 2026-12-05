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


def test_extract_python_decorated_routes_and_classes(tmp_path: Path) -> None:
    routes_file = tmp_path / "routes.py"
    routes_file.write_text(
        "\n".join(
            [
                "from dataclasses import dataclass",
                "",
                "@dataclass(frozen=True)",
                "class ItemSchema:",
                "    name: str",
                "",
                '    @property',
                "    def label(self) -> str:",
                "        return self.name",
                "",
                '@router.get("/items")',
                "async def list_items(limit: int = 10) -> list[dict]:",
                "    return []",
                "",
                "@router.post(",
                '    "/items",',
                "    status_code=201,",
                ")",
                '@require_role("admin")',
                "def create_item(payload: ItemSchema) -> dict:",
                '    return {"name": payload.name}',
            ]
        ),
        encoding="utf-8",
    )

    symbols = extract_symbols(routes_file)
    by_name = {(s["kind"], s["name"]): s for s in symbols}

    cls_sym = by_name[("class", "ItemSchema")]
    assert cls_sym["start_line"] == 3
    assert cls_sym["end_line"] == 9
    assert cls_sym["signature"] == "@dataclass(frozen=True) class ItemSchema"

    prop_sym = by_name[("def", "label")]
    assert prop_sym["start_line"] == 7
    assert prop_sym["end_line"] == 9
    assert prop_sym["signature"].startswith("@property def label(")

    get_sym = by_name[("async def", "list_items")]
    assert get_sym["start_line"] == 11
    assert get_sym["end_line"] == 13
    assert '@router.get("/items")' in get_sym["signature"]
    assert "async def list_items(" in get_sym["signature"]

    post_sym = by_name[("def", "create_item")]
    assert post_sym["start_line"] == 15
    assert post_sym["end_line"] == 21
    assert "@router.post('/items', status_code=201)" in post_sym["signature"]
    assert '@require_role("admin")' in post_sym["signature"]
    assert "def create_item(" in post_sym["signature"]


def test_extract_polyglot_multiline_ts_tsx_go_rust_and_balanced_braces(tmp_path: Path) -> None:
    tsx_file = tmp_path / "Hero.tsx"
    tsx_file.write_text(
        "\n".join(
            [
                "// export function CommentedOutFake() {",
                "/* export const BlockCommentFake = ({ x }: Props) => {",
                "  return null;",
                "}; */",
                "export interface HeroProps<T = string>",
                "  extends BaseProps {",
                "  title: T;",
                '  hint?: "{ not a block }";',
                "}",
                "",
                "export type ApiResult<T> =",
                "  | { ok: true; data: T }",
                "  | { ok: false; error: string };",
                "",
                "export const Hero = ({",
                "  title,",
                '  subtitle = "} ignored brace",',
                "}: {",
                "  title: string;",
                "  subtitle?: string;",
                "}) => {",
                "  // } comment brace inside body",
                "  /* { block comment } */",
                "  const pattern = /\\{foo\\}/g;",
                "  return (",
                "    <section>",
                "      <p>Don't break on apostrophe</p>",
                "      <span>{`${title} } ${subtitle}`}</span>",
                "    </section>",
                "  );",
                "};",
                "",
                "export const Badge = ({",
                "  label,",
                "}: BadgeProps) => (",
                "  <span>{label}</span>",
                ");",
                "",
                "export default function PageShell({",
                "  children,",
                "}: PageProps) {",
                "  return <main>{children}</main>;",
                "}",
                "",
                "export class ApiClient {",
                "  async fetchItems(",
                "    orgId: string,",
                "    opts: { limit: number },",
                "  ): Promise<string[]> {",
                "    return [orgId];",
                "  }",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    tsx_syms = extract_symbols(tsx_file)
    names = [s["name"] for s in tsx_syms]
    assert "CommentedOutFake" not in names
    assert "BlockCommentFake" not in names

    by_ts = {(s["kind"], s["name"]): s for s in tsx_syms}
    assert by_ts[("interface", "HeroProps")]["start_line"] == 5
    assert by_ts[("interface", "HeroProps")]["end_line"] == 9
    assert by_ts[("type", "ApiResult")]["start_line"] == 11
    assert by_ts[("type", "ApiResult")]["end_line"] == 13

    hero = by_ts[("component", "Hero")]
    assert hero["start_line"] == 15
    assert hero["end_line"] == 31
    assert "=>" in hero["signature"]

    badge = by_ts[("component", "Badge")]
    assert badge["start_line"] == 33
    assert badge["end_line"] == 37

    page_shell = by_ts[("component", "PageShell")]
    assert page_shell["start_line"] == 39
    assert page_shell["end_line"] == 43

    api_client = by_ts[("class", "ApiClient")]
    assert api_client["start_line"] == 45
    assert api_client["end_line"] == 52

    fetch_items = by_ts[("method", "fetchItems")]
    assert fetch_items["start_line"] == 46
    assert fetch_items["end_line"] == 51

    go_file = tmp_path / "server.go"
    go_file.write_text(
        "\n".join(
            [
                "package main",
                "",
                "type Server struct {",
                "    Addr string",
                "}",
                "",
                "func (s *Server) Handle(",
                "    ctx context.Context,",
                "    req *Request, // ) ignored",
                ") (",
                "    *Response,",
                "    error,",
                ") {",
                '    raw := `{"close": "}"}`',
                "    /* } ignored block comment */",
                "    return &Response{Body: raw}, nil",
                "}",
                "",
                "func (s *Store[T]) Get(id string) (T, bool) {",
                "    var zero T",
                "    return zero, false",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    go_syms = extract_symbols(go_file)
    by_go = {(s["kind"], s["name"]): s for s in go_syms}
    assert by_go[("struct", "Server")]["start_line"] == 3
    assert by_go[("struct", "Server")]["end_line"] == 5
    handle_sym = by_go[("function", "Handle")]
    assert handle_sym["start_line"] == 7
    assert handle_sym["end_line"] == 17
    assert "func (s *Server) Handle(" in handle_sym["signature"]
    get_sym = by_go[("function", "Get")]
    assert get_sym["start_line"] == 19
    assert get_sym["end_line"] == 22

    rs_file = tmp_path / "service.rs"
    rs_file.write_text(
        "\n".join(
            [
                "#[derive(Debug, Clone)]",
                "pub struct Server<T> {",
                "    inner: T,",
                "}",
                "",
                "pub enum Event {",
                "    Started,",
                "    Stopped,",
                "}",
                "",
                "pub trait Handler<T> {",
                "    fn name(&self) -> &str;",
                "}",
                "",
                "impl<T: Clone> Handler<T> for Server<T>",
                "where",
                "    T: Send,",
                "{",
                "    fn name(&self) -> &str {",
                '        "server"',
                "    }",
                "",
                "    pub async fn handle_request<'a>(",
                "        &self,",
                "        payload: &'a str,",
                "    ) -> Result<(), String>",
                "    where",
                "        T: Sync,",
                "    {",
                '        let raw = r#"{ "}" /* } */"#;',
                "        /* /* nested } comment */ */",
                "        let _ = (raw, payload);",
                "        Ok(())",
                "    }",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    rs_syms = extract_symbols(rs_file)
    assert any(s["kind"] == "struct" and s["name"] == "Server" and s["start_line"] == 2 and s["end_line"] == 4 for s in rs_syms)
    assert any(s["kind"] == "enum" and s["name"] == "Event" and s["start_line"] == 6 and s["end_line"] == 9 for s in rs_syms)
    assert any(s["kind"] == "trait" and s["name"] == "Handler" and s["start_line"] == 11 and s["end_line"] == 13 for s in rs_syms)
    assert any(s["kind"] == "impl" and s["name"] == "Handler for Server" and s["start_line"] == 15 and s["end_line"] == 35 for s in rs_syms)
    assert any(
        s["kind"] == "function"
        and s["name"] == "handle_request"
        and s["start_line"] == 23
        and s["end_line"] == 34
        and "pub async fn handle_request<'a>(" in s["signature"]
        for s in rs_syms
    )
