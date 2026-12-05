"""Unit tests for brickai.core.ingest (Content Ingestion Engine)."""

from __future__ import annotations

import io
import json
import sys
import types
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from brickai.core.ingest import ingest_source
from brickai.core.policy_guard import PolicyViolation


def _make_docx(path: Path) -> None:
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Architecture Spec</dc:title>"
        "</cp:coreProperties>"
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr><w:r><w:t>Overview</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>First paragraph</w:t><w:tab/><w:t>details.</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Second paragraph.</w:t></w:r></w:p>"
        "</w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("docProps/core.xml", core_xml)
        zf.writestr("word/document.xml", doc_xml)


def _make_pptx(path: Path) -> None:
    def _slide(text: str) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            "<p:cSld><p:spTree><p:sp><p:txBody>"
            f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
            "</p:txBody></p:sp></p:spTree></p:cSld>"
            "</p:sld>"
        )

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", _slide("Title Slide"))
        zf.writestr("ppt/slides/slide10.xml", _slide("Closing Slide"))
        zf.writestr("ppt/slides/slide2.xml", _slide("Agenda Slide"))


def _make_xlsx(path: Path) -> None:
    shared_strings = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>Service</t></si>"
        "<si><t>Status</t></si>"
        "<si><t>Ingestor</t></si>"
        "<si><t>Ready</t></si>"
        "</sst>"
    )
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
        "</sheetData>"
        "</worksheet>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", shared_strings)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)


def test_ingest_local_html_to_markdown(tmp_path: Path) -> None:
    html_file = tmp_path / "guide.html"
    html_file.write_text(
        """<!doctype html>
<html>
<head>
  <title>Guide Title</title>
  <style>body { display: none; }</style>
  <script>console.log("secret script payload");</script>
</head>
<body>
  <nav><a href="/home">Nav Home</a> | <a href="/login">Nav Login</a></nav>
  <main>
    <h1>Main Heading</h1>
    <p>Read the <a href="https://example.com/docs">Official Docs</a> and use <code>brickai ingest</code>.</p>
    <h2>Steps</h2>
    <ul>
      <li>First step</li>
      <li>Second step</li>
    </ul>
    <pre><code class="language-python">def greet():
    return "hello"
</code></pre>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )

    res = ingest_source("guide.html", root=tmp_path)
    assert res["ok"] is True
    assert res["backend"] == "stdlib-html"
    assert res["title"] == "Guide Title"
    assert res["truncated"] is False
    assert res["out_path"] is None

    md = res["markdown"]
    assert res["chars"] == len(md)
    assert "secret script payload" not in md
    assert "display: none" not in md
    assert "Nav Home" not in md
    assert "# Main Heading" in md
    assert "## Steps" in md
    assert "[Official Docs](https://example.com/docs)" in md
    assert "`brickai ingest`" in md
    assert "- First step" in md
    assert "- Second step" in md
    assert "```python\ndef greet():\n    return \"hello\"\n```" in md


def test_ingest_docx_and_pptx_and_xlsx_stdlib(tmp_path: Path) -> None:
    docx_path = tmp_path / "spec.docx"
    _make_docx(docx_path)
    res_docx = ingest_source("spec.docx", root=tmp_path)
    assert res_docx["ok"] is True
    assert res_docx["backend"] == "stdlib-docx"
    assert res_docx["title"] == "Architecture Spec"
    assert "# Overview" in res_docx["markdown"]
    assert "First paragraph details." in res_docx["markdown"]
    assert "Second paragraph." in res_docx["markdown"]

    pptx_path = tmp_path / "deck.pptx"
    _make_pptx(pptx_path)
    res_pptx = ingest_source("deck.pptx", root=tmp_path)
    assert res_pptx["ok"] is True
    assert res_pptx["backend"] == "stdlib-pptx"
    md_pptx = res_pptx["markdown"]
    assert "## Slide 1" in md_pptx
    assert "## Slide 2" in md_pptx
    assert "## Slide 10" in md_pptx
    assert md_pptx.index("Title Slide") < md_pptx.index("Agenda Slide") < md_pptx.index("Closing Slide")

    xlsx_path = tmp_path / "matrix.xlsx"
    _make_xlsx(xlsx_path)
    res_xlsx = ingest_source("matrix.xlsx", root=tmp_path)
    assert res_xlsx["ok"] is True
    assert res_xlsx["backend"] == "stdlib-xlsx"
    assert "| Service | Status |" in res_xlsx["markdown"]
    assert "| Ingestor | Ready |" in res_xlsx["markdown"]


def test_ingest_text_json_csv_py_and_truncation(tmp_path: Path) -> None:
    (tmp_path / "notes.md").write_text("# Notes\n\n" + ("alpha " * 30), encoding="utf-8")
    (tmp_path / "data.json").write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    (tmp_path / "table.csv").write_text("col1,col2\nval1,val2\n", encoding="utf-8")
    (tmp_path / "mod.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    res_md = ingest_source("notes.md", max_chars=40, root=tmp_path)
    assert res_md["truncated"] is True
    assert res_md["chars"] == 40
    assert len(res_md["markdown"]) == 40

    res_json = ingest_source("data.json", root=tmp_path)
    assert res_json["backend"] == "stdlib-json"
    assert '"hello": "world"' in res_json["markdown"]

    res_csv = ingest_source("table.csv", root=tmp_path)
    assert res_csv["backend"] == "stdlib-csv"
    assert "| col1 | col2 |" in res_csv["markdown"]
    assert "| val1 | val2 |" in res_csv["markdown"]

    res_py = ingest_source("mod.py", root=tmp_path)
    assert res_py["backend"] == "stdlib-code"
    assert "```python\ndef add(a, b):" in res_py["markdown"]


def test_ingest_ssrf_rejection_and_redirect_ssrf(tmp_path: Path) -> None:
    for bad_url in (
        "http://127.0.0.1/admin",
        "http://localhost:8080/health",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
    ):
        with pytest.raises(PolicyViolation):
            ingest_source(bad_url, root=tmp_path)

    class _RedirectResp(io.BytesIO):
        def __init__(self) -> None:
            super().__init__(b"<html><body>secret</body></html>")
            self.headers = {"Content-Type": "text/html; charset=utf-8"}

        def geturl(self) -> str:
            return "http://127.0.0.1/internal"

        def __enter__(self) -> "_RedirectResp":
            return self

        def __exit__(self, *args: object) -> None:
            self.close()

    with patch("brickai.core.ingest.urllib.request.urlopen", return_value=_RedirectResp()):
        with pytest.raises(PolicyViolation) as exc_info:
            ingest_source("https://example.com/redirect", root=tmp_path)
        assert exc_info.value.code == "BLOCKED_IP_ADDRESS"


def test_ingest_url_urllib_and_optional_crawl4ai(tmp_path: Path) -> None:
    fake_openai = "sk-proj-" + "1234567890abcdef123456"

    class _FakeResp(io.BytesIO):
        def __init__(self) -> None:
            html = (
                "<html><head><title>Remote Page</title></head>"
                "<body><nav>Skip me</nav><h1>Docs</h1>"
                f'<p>See <a href="/api">API</a> key {fake_openai}</p></body></html>'
            ).encode("utf-8")
            super().__init__(html)
            self.headers = {"Content-Type": "text/html; charset=utf-8"}

        def geturl(self) -> str:
            return "https://example.com/docs"

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            self.close()

    with patch("brickai.core.ingest.urllib.request.urlopen", return_value=_FakeResp()):
        res = ingest_source("https://example.com/docs", root=tmp_path)

    assert res["ok"] is True
    assert res["backend"] == "urllib"
    assert res["title"] == "Remote Page"
    assert "Skip me" not in res["markdown"]
    assert "[API](https://example.com/api)" in res["markdown"]
    assert fake_openai not in res["markdown"]
    assert "[REDACTED]" in res["markdown"]

    # Optional crawl4ai backend when available
    fake_crawl4ai = types.ModuleType("crawl4ai")

    class _FakeCrawler:
        async def __aenter__(self) -> "_FakeCrawler":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def arun(self, url: str) -> types.SimpleNamespace:
            return types.SimpleNamespace(
                url=url,
                markdown="# Crawled\n\nContent from crawl4ai",
                metadata={"title": "Crawled Title"},
            )

    fake_crawl4ai.AsyncWebCrawler = _FakeCrawler  # type: ignore[attr-defined]
    with patch.dict(sys.modules, {"crawl4ai": fake_crawl4ai}):
        res_c4 = ingest_source("https://example.com/js", root=tmp_path)
    assert res_c4["backend"] == "crawl4ai"
    assert res_c4["title"] == "Crawled Title"
    assert "# Crawled" in res_c4["markdown"]


def test_ingest_secret_redaction_and_out_path_write(tmp_path: Path) -> None:
    fake_openai = "sk-proj-" + "1234567890abcdef123456"
    fake_github = "ghp_" + "abcdefghijklmnop123456"
    fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
    fake_bearer = "super_secret_bearer_" + "token_999"

    src = tmp_path / "secrets.txt"
    src.write_text(
        "\n".join(
            [
                f"OPENAI_API_KEY={fake_openai}",
                f"GITHUB_TOKEN={fake_github}",
                f"AWS_KEY={fake_aws}",
                f"Authorization: Bearer {fake_bearer}",
            ]
        ),
        encoding="utf-8",
    )

    res = ingest_source("secrets.txt", out_path="docs/ingested/clean.md", root=tmp_path)
    assert res["ok"] is True
    out_file = tmp_path / "docs" / "ingested" / "clean.md"
    assert res["out_path"] == str(out_file)
    assert out_file.is_file()

    written = out_file.read_text(encoding="utf-8")
    for secret in (fake_openai, fake_github, fake_aws, fake_bearer):
        assert secret not in res["markdown"]
        assert secret not in written
    assert "[REDACTED]" in written

    with pytest.raises(ValueError):
        ingest_source("secrets.txt", out_path="../escape.md", root=tmp_path)

    with pytest.raises(ValueError):
        ingest_source("../outside.txt", root=tmp_path)
