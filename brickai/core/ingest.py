"""Content Ingestion Engine: safe URL and local document conversion to Markdown."""

from __future__ import annotations

import asyncio
import concurrent.futures
import csv
import importlib
import io
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

try:
    from brickai.core import policy_guard
    from brickai.core.paths import repo_root, resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    import policy_guard  # type: ignore[no-redef]
    from paths import repo_root, resolve_within_root  # type: ignore[no-redef]

DEFAULT_MAX_CHARS = 24000
MAX_HTTP_BYTES = 5_000_000
MAX_FILE_BYTES = 50_000_000
MAX_XML_UNCOMPRESSED_BYTES = 20_000_000

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_LANG_CLASS_RE = re.compile(r"(?:^|\s)(?:language|lang)-([A-Za-z0-9_+-]+)")
_DOCX_HEADING_RE = re.compile(r"^(?:heading|h)\s*([1-6])$", re.IGNORECASE)
_PPTX_SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
_XLSX_SHEET_RE = re.compile(r"^xl/worksheets/sheet(\d+)\.xml$")

_SKIP_HTML_TAGS = frozenset({"script", "style", "nav", "noscript", "template"})
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_BLOCK_BREAK_TAGS = frozenset({"div", "section", "article", "main", "header", "footer", "aside", "tr"})

_HTML_EXTS = frozenset({".html", ".htm", ".xhtml"})
_TEXT_EXTS = frozenset({".md", ".markdown", ".txt", ".rst", ".log"})
_CSV_EXTS = frozenset({".csv", ".tsv"})
_CODE_LANG_BY_EXT = {
    ".py": "python",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".js": "javascript",
    ".ts": "typescript",
    ".sh": "bash",
}


class _HtmlToMarkdownParser(HTMLParser):
    """Convert HTML to clean Markdown while stripping script/style/nav blocks."""

    def __init__(self, base_url: str | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self._skip_depth = 0
        self._in_title = False
        self._title_parts: list[str] = []
        self._in_pre = 0
        self._pre_lang = ""
        self._pre_parts: list[str] = []
        self._in_code_inline = False
        self._inline_code_parts: list[str] = []
        self._heading_level: int | None = None
        self._heading_parts: list[str] = []
        self._link_href: str | None = None
        self._link_parts: list[str] | None = None
        self._list_stack: list[tuple[str, int]] = []
        self._in_li_depth = 0
        self._chunks: list[str] = []

    @staticmethod
    def _extract_lang(class_attr: str) -> str:
        match = _LANG_CLASS_RE.search(class_attr or "")
        return match.group(1).lower() if match else ""

    def _trailing_newlines(self) -> int:
        tail = "".join(self._chunks[-4:])
        count = 0
        for ch in reversed(tail):
            if ch == "\n":
                count += 1
            elif ch in (" ", "\t", "\r") and count == 0:
                continue
            else:
                break
        return count

    def _strip_trailing_inline_spaces(self) -> None:
        while self._chunks:
            last = self._chunks[-1]
            stripped = last.rstrip(" \t")
            if stripped != last:
                if stripped:
                    self._chunks[-1] = stripped
                    break
                self._chunks.pop()
            else:
                break

    def _ensure_newline(self) -> None:
        if not self._chunks:
            return
        self._strip_trailing_inline_spaces()
        if not self._chunks:
            return
        if self._trailing_newlines() < 1:
            self._chunks.append("\n")

    def _ensure_blank_line(self) -> None:
        if not self._chunks:
            return
        self._strip_trailing_inline_spaces()
        if not self._chunks:
            return
        nl = self._trailing_newlines()
        if nl == 0:
            self._chunks.append("\n\n")
        elif nl == 1:
            self._chunks.append("\n")

    def _append_text(self, text: str) -> None:
        if not text:
            return
        if self._in_pre > 0:
            self._pre_parts.append(text)
        elif self._in_code_inline:
            self._inline_code_parts.append(text)
        elif self._link_parts is not None:
            self._link_parts.append(text)
        elif self._heading_level is not None:
            self._heading_parts.append(text)
        else:
            self._chunks.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SKIP_HTML_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag == "title":
            self._in_title = True
            return

        if tag in _HEADING_TAGS:
            self._ensure_blank_line()
            self._heading_level = _HEADING_TAGS[tag]
            self._heading_parts = []
            return

        if tag == "pre":
            if self._in_pre == 0:
                self._ensure_blank_line()
                self._pre_lang = self._extract_lang(attr_map.get("class", ""))
                self._pre_parts = []
            self._in_pre += 1
            return

        if tag == "code":
            if self._in_pre > 0:
                if not self._pre_lang:
                    self._pre_lang = self._extract_lang(attr_map.get("class", ""))
            else:
                self._in_code_inline = True
                self._inline_code_parts = []
            return

        if tag == "a":
            raw_href = attr_map.get("href", "").strip()
            if raw_href and not raw_href.lower().startswith(("javascript:", "vbscript:", "data:")):
                if self.base_url and not raw_href.startswith("#"):
                    resolved_href = urljoin(self.base_url, raw_href)
                else:
                    resolved_href = raw_href
            else:
                resolved_href = ""
            self._link_href = resolved_href
            self._link_parts = []
            return

        if tag in ("ul", "ol"):
            if not self._list_stack:
                self._ensure_blank_line()
            else:
                self._ensure_newline()
            self._list_stack.append((tag, 0))
            return

        if tag == "li":
            self._ensure_newline()
            indent = "  " * max(0, len(self._list_stack) - 1)
            if self._list_stack:
                ltype, count = self._list_stack[-1]
                count += 1
                self._list_stack[-1] = (ltype, count)
                bullet = f"{count}. " if ltype == "ol" else "- "
            else:
                bullet = "- "
            self._chunks.append(f"{indent}{bullet}")
            self._in_li_depth += 1
            return

        if tag == "br":
            self._append_text("\n")
            return

        if tag == "hr":
            self._ensure_blank_line()
            self._chunks.append("---\n\n")
            return

        if tag == "blockquote":
            self._ensure_blank_line()
            self._chunks.append("> ")
            return

        if tag == "p":
            if self._in_li_depth == 0:
                self._ensure_blank_line()
            return

        if tag in _BLOCK_BREAK_TAGS:
            if self._in_li_depth == 0:
                self._ensure_newline()
            return

        if tag in ("td", "th"):
            tail = "".join(self._chunks[-2:])
            if tail and not tail.endswith(("\n", "| ")):
                self._chunks.append(" | ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._skip_depth > 0 or tag in _SKIP_HTML_TAGS:
            return
        if tag == "br":
            self._append_text("\n")
        elif tag == "hr":
            self._ensure_blank_line()
            self._chunks.append("---\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_HTML_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return

        if tag == "title":
            self._in_title = False
            return

        if tag in _HEADING_TAGS:
            if self._heading_level is not None:
                heading_text = re.sub(r"\s+", " ", "".join(self._heading_parts)).strip()
                level = self._heading_level
                self._heading_level = None
                self._heading_parts = []
                if heading_text:
                    self._ensure_blank_line()
                    self._chunks.append(f"{'#' * level} {heading_text}\n\n")
            return

        if tag == "pre":
            if self._in_pre > 0:
                self._in_pre -= 1
                if self._in_pre == 0:
                    code_body = "".join(self._pre_parts).strip("\r\n")
                    lang = self._pre_lang
                    self._pre_lang = ""
                    self._pre_parts = []
                    fence = "````" if "```" in code_body else "```"
                    self._ensure_blank_line()
                    self._chunks.append(f"{fence}{lang}\n{code_body}\n{fence}\n\n")
            return

        if tag == "code":
            if self._in_pre == 0 and self._in_code_inline:
                code_text = re.sub(r"\s+", " ", "".join(self._inline_code_parts)).strip()
                self._in_code_inline = False
                self._inline_code_parts = []
                if code_text:
                    tick = "``" if "`" in code_text else "`"
                    if tick == "``" and (code_text.startswith("`") or code_text.endswith("`")):
                        formatted = f"{tick} {code_text} {tick}"
                    else:
                        formatted = f"{tick}{code_text}{tick}"
                    self._append_text(formatted)
            return

        if tag == "a":
            if self._link_parts is not None:
                label = re.sub(r"\s+", " ", "".join(self._link_parts)).strip()
                href = self._link_href or ""
                self._link_parts = None
                self._link_href = None
                if label and href:
                    self._append_text(f"[{label}]({href})")
                elif label:
                    self._append_text(label)
                elif href:
                    self._append_text(f"<{href}>")
            return

        if tag in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            if not self._list_stack:
                self._ensure_blank_line()
            return

        if tag == "li":
            if self._in_li_depth > 0:
                self._in_li_depth -= 1
            self._ensure_newline()
            return

        if tag == "blockquote":
            self._ensure_blank_line()
            return

        if tag == "p":
            if self._in_li_depth == 0:
                self._ensure_blank_line()
            else:
                self._ensure_newline()
            return

        if tag in _BLOCK_BREAK_TAGS:
            if self._in_li_depth == 0:
                self._ensure_newline()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self._title_parts.append(data)
            return
        if self._in_pre > 0:
            self._append_text(data)
            return

        normalized = re.sub(r"[ \t\r\n]+", " ", data.replace("\xa0", " "))
        if not normalized:
            return

        # Only avoid leading space at line starts / markers when appending directly to chunks.
        if (
            not self._in_code_inline
            and self._link_parts is None
            and self._heading_level is None
        ):
            tail = "".join(self._chunks[-2:])
            if not tail or tail.endswith(("\n", "- ", "> ", ". ")):
                normalized = normalized.lstrip(" ")
                if not normalized:
                    return

        self._append_text(normalized)

    def result(self) -> tuple[str, str]:
        raw_md = "".join(self._chunks)
        cleaned = _clean_markdown_preserving_fences(raw_md)
        title = re.sub(r"\s+", " ", "".join(self._title_parts)).strip()
        if not title:
            title = _extract_first_heading(cleaned)
        return title, cleaned


def _clean_markdown_preserving_fences(raw_md: str) -> str:
    lines = raw_md.splitlines()
    out_lines: list[str] = []
    in_fence = False
    fence_marker = ""
    blank_run = 0

    for line in lines:
        stripped = line.strip()
        if not in_fence and (stripped.startswith("```") or stripped.startswith("````")):
            in_fence = True
            fence_marker = "````" if stripped.startswith("````") else "```"
            blank_run = 0
            out_lines.append(line.rstrip())
            continue
        if in_fence:
            out_lines.append(line)
            if stripped == fence_marker:
                in_fence = False
                fence_marker = ""
            continue

        clean_line = line.rstrip()
        if not clean_line:
            blank_run += 1
            if blank_run <= 1 and out_lines:
                out_lines.append("")
        else:
            blank_run = 0
            out_lines.append(clean_line)

    return "\n".join(out_lines).strip()


def _extract_first_heading(markdown: str) -> str:
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            heading = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading)
            if heading:
                return heading
    return ""


def _html_to_markdown(html_text: str, *, base_url: str | None = None, default_title: str = "") -> tuple[str, str]:
    parser = _HtmlToMarkdownParser(base_url=base_url)
    parser.feed(html_text)
    parser.close()
    title, markdown = parser.result()
    return title or default_title, markdown


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _read_zip_xml(zf: zipfile.ZipFile, member: str) -> ET.Element:
    info = zf.getinfo(member)
    if info.file_size > MAX_XML_UNCOMPRESSED_BYTES:
        raise ValueError(f"Archive entry {member!r} exceeds maximum allowed uncompressed size")
    data = zf.read(member)
    return ET.fromstring(data)


def _read_core_title(zf: zipfile.ZipFile) -> str:
    if "docProps/core.xml" not in zf.namelist():
        return ""
    try:
        root = _read_zip_xml(zf, "docProps/core.xml")
    except (ET.ParseError, KeyError, ValueError):
        return ""
    for elem in root.iter():
        if _local_name(elem.tag) == "title" and elem.text:
            cleaned = elem.text.strip()
            if cleaned:
                return cleaned
    return ""


def _extract_docx_stdlib(path: Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError(f"Invalid .docx archive {path.name!r}: missing word/document.xml")
            core_title = _read_core_title(zf)
            root = _read_zip_xml(zf, "word/document.xml")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid .docx archive {path.name!r}: {exc}") from exc
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML in .docx archive {path.name!r}: {exc}") from exc

    paragraphs: list[str] = []
    first_heading = ""
    for elem in root.iter():
        if _local_name(elem.tag) != "p":
            continue
        heading_prefix = ""
        parts: list[str] = []
        for child in elem.iter():
            cname = _local_name(child.tag)
            if cname == "pStyle" and not heading_prefix:
                style_val = ""
                for attr_k, attr_v in child.attrib.items():
                    if _local_name(attr_k) == "val":
                        style_val = attr_v.strip()
                        break
                if style_val.lower() == "title":
                    heading_prefix = "# "
                else:
                    h_match = _DOCX_HEADING_RE.match(style_val)
                    if h_match:
                        heading_prefix = "#" * int(h_match.group(1)) + " "
            elif cname == "t" and child.text:
                parts.append(child.text)
            elif cname == "tab":
                parts.append(" ")
            elif cname in ("br", "cr"):
                parts.append("\n")

        text = "".join(parts).strip()
        if text:
            if heading_prefix and not first_heading:
                first_heading = text
            paragraphs.append(f"{heading_prefix}{text}" if heading_prefix else text)

    if not paragraphs:
        fallback_parts = [chunk.strip() for chunk in root.itertext() if chunk.strip()]
        if fallback_parts:
            paragraphs.append(" ".join(fallback_parts))

    markdown = "\n\n".join(paragraphs).strip()
    title = core_title or first_heading or path.stem
    return title, markdown


def _extract_pptx_stdlib(path: Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            slide_entries: list[tuple[int, str]] = []
            for name in zf.namelist():
                match = _PPTX_SLIDE_RE.fullmatch(name)
                if match:
                    slide_entries.append((int(match.group(1)), name))
            if not slide_entries:
                raise ValueError(
                    f"Invalid .pptx archive {path.name!r}: no ppt/slides/slide*.xml entries found"
                )
            slide_entries.sort(key=lambda item: item[0])
            core_title = _read_core_title(zf)

            sections: list[str] = []
            first_line = ""
            for slide_num, entry_name in slide_entries:
                root = _read_zip_xml(zf, entry_name)
                slide_lines: list[str] = []
                for elem in root.iter():
                    if _local_name(elem.tag) != "p":
                        continue
                    parts = [
                        child.text
                        for child in elem.iter()
                        if _local_name(child.tag) == "t" and child.text
                    ]
                    line = "".join(parts).strip()
                    if line:
                        if not first_line:
                            first_line = line
                        slide_lines.append(line)

                if not slide_lines:
                    fallback = [chunk.strip() for chunk in root.itertext() if chunk.strip()]
                    if fallback:
                        slide_lines.append(" ".join(fallback))

                if slide_lines:
                    sections.append(f"## Slide {slide_num}\n\n" + "\n\n".join(slide_lines))
                else:
                    sections.append(f"## Slide {slide_num}")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid .pptx archive {path.name!r}: {exc}") from exc
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML in .pptx archive {path.name!r}: {exc}") from exc

    markdown = "\n\n".join(sections).strip()
    title = core_title or first_line or path.stem
    return title, markdown


def _extract_xlsx_stdlib(path: Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                ss_root = _read_zip_xml(zf, "xl/sharedStrings.xml")
                for si in ss_root.iter():
                    if _local_name(si.tag) == "si":
                        txt = "".join(
                            t.text for t in si.iter() if _local_name(t.tag) == "t" and t.text
                        )
                        shared_strings.append(txt)

            sheet_entries: list[tuple[int, str]] = []
            for name in zf.namelist():
                match = _XLSX_SHEET_RE.fullmatch(name)
                if match:
                    sheet_entries.append((int(match.group(1)), name))
            if not sheet_entries:
                raise ValueError(
                    f"Invalid .xlsx archive {path.name!r}: no xl/worksheets/sheet*.xml entries found"
                )
            sheet_entries.sort(key=lambda item: item[0])
            core_title = _read_core_title(zf)

            sections: list[str] = []
            for sheet_num, entry_name in sheet_entries:
                sheet_root = _read_zip_xml(zf, entry_name)
                rows: list[list[str]] = []
                for row_elem in sheet_root.iter():
                    if _local_name(row_elem.tag) != "row":
                        continue
                    row_vals: list[str] = []
                    for cell in row_elem:
                        if _local_name(cell.tag) != "c":
                            continue
                        cell_type = cell.attrib.get("t", "")
                        val = ""
                        if cell_type == "inlineStr":
                            val = "".join(
                                t.text for t in cell.iter() if _local_name(t.tag) == "t" and t.text
                            )
                        else:
                            v_elem = next(
                                (c for c in cell if _local_name(c.tag) == "v"),
                                None,
                            )
                            if v_elem is not None and v_elem.text is not None:
                                raw_v = v_elem.text
                                if cell_type == "s":
                                    try:
                                        val = shared_strings[int(raw_v)]
                                    except (ValueError, IndexError):
                                        val = raw_v
                                else:
                                    val = raw_v
                        row_vals.append(val.strip())
                    if any(row_vals):
                        rows.append(row_vals)
                if rows:
                    sections.append(f"## Sheet {sheet_num}\n\n{_rows_to_markdown_table(rows)}")
                else:
                    sections.append(f"## Sheet {sheet_num}")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid .xlsx archive {path.name!r}: {exc}") from exc
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML in .xlsx archive {path.name!r}: {exc}") from exc

    return core_title or path.stem, "\n\n".join(sections).strip()


def _rows_to_markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    if width == 0:
        return ""

    def _pad(row: list[str]) -> list[str]:
        escaped = [cell.replace("|", "\\|").replace("\n", " ").strip() for cell in row]
        return escaped + [""] * (width - len(escaped))

    header = _pad(rows[0])
    sep = ["---"] * width
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for row in rows[1:]:
        lines.append("| " + " | ".join(_pad(row)) + " |")
    return "\n".join(lines)


def _try_crawl4ai(url: str) -> tuple[str, str] | None:
    try:
        crawl4ai_mod = importlib.import_module("crawl4ai")
    except ImportError:
        return None

    crawler_cls = getattr(crawl4ai_mod, "AsyncWebCrawler", None)
    if crawler_cls is None:
        return None

    async def _crawl() -> Any:
        async with crawler_cls() as crawler:
            return await crawler.arun(url=url)

    def _run_coro() -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(_crawl())
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _crawl()).result()

    try:
        result = _run_coro()
    except policy_guard.PolicyViolation:
        raise
    except Exception:
        return None

    if result is None:
        return None

    final_url = getattr(result, "url", None)
    if isinstance(final_url, str) and "://" in final_url:
        policy_guard.validate_url(final_url, mode="gated-network")

    raw_md = getattr(result, "markdown", None)
    if raw_md is None:
        return None
    if isinstance(raw_md, str):
        md_text = raw_md
    else:
        md_text = (
            getattr(raw_md, "raw_markdown", None)
            or getattr(raw_md, "fit_markdown", None)
            or str(raw_md)
        )

    title = ""
    meta = getattr(result, "metadata", None)
    if isinstance(meta, dict) and isinstance(meta.get("title"), str):
        title = meta["title"].strip()
    elif isinstance(getattr(result, "title", None), str):
        title = result.title.strip()

    if not title:
        title = _extract_first_heading(md_text) or urlsplit(url).netloc
    return title, md_text.strip()


def _try_markitdown(path: Path) -> str | None:
    try:
        mod = importlib.import_module("markitdown")
    except ImportError:
        return None
    cls = getattr(mod, "MarkItDown", None)
    if cls is None:
        return None
    try:
        converter = cls()
        res = converter.convert(str(path))
    except Exception:
        return None
    text = getattr(res, "text_content", None) or getattr(res, "markdown", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    return None


def _try_docling(path: Path) -> str | None:
    try:
        mod = importlib.import_module("docling.document_converter")
    except ImportError:
        return None
    cls = getattr(mod, "DocumentConverter", None)
    if cls is None:
        return None
    try:
        converter = cls()
        res = converter.convert(str(path))
        doc = getattr(res, "document", None)
        if doc is not None and hasattr(doc, "export_to_markdown"):
            text = doc.export_to_markdown()
            if isinstance(text, str) and text.strip():
                return text.strip()
    except Exception:
        return None
    return None


def _try_pypdf(path: Path) -> str | None:
    try:
        mod = importlib.import_module("pypdf")
    except ImportError:
        return None
    reader_cls = getattr(mod, "PdfReader", None)
    if reader_cls is None:
        return None
    try:
        reader = reader_cls(str(path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        joined = "\n\n".join(p for p in pages if p)
        return joined or None
    except Exception:
        return None


def _ingest_url(url: str) -> tuple[str, str, str, str]:
    validated_url = policy_guard.validate_url(url, mode="gated-network")

    crawled = _try_crawl4ai(validated_url)
    if crawled is not None:
        title, md_text = crawled
        return validated_url, "crawl4ai", title, md_text

    req = urllib.request.Request(
        validated_url,
        headers={
            "User-Agent": "BrickAITools-Ingest/2.0",
            "Accept": "text/html,text/markdown,text/plain,application/json,*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        final_url = resp.geturl() if hasattr(resp, "geturl") else None
        if isinstance(final_url, str) and "://" in final_url:
            policy_guard.validate_url(final_url, mode="gated-network")
        raw_bytes = resp.read(MAX_HTTP_BYTES)
        headers = getattr(resp, "headers", None)
        content_type = ""
        charset = "utf-8"
        if headers is not None:
            if hasattr(headers, "get"):
                content_type = str(headers.get("Content-Type") or "").lower()
            if hasattr(headers, "get_content_charset"):
                charset = headers.get_content_charset() or "utf-8"

    decoded = raw_bytes.decode(charset, errors="replace")
    fallback_title = urlsplit(validated_url).netloc or validated_url

    if "application/json" in content_type or urlsplit(validated_url).path.lower().endswith(".json"):
        try:
            formatted = json.dumps(json.loads(decoded), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            formatted = decoded.strip()
        return validated_url, "urllib", fallback_title, f"```json\n{formatted}\n```"

    if "text/csv" in content_type or urlsplit(validated_url).path.lower().endswith(".csv"):
        rows = list(csv.reader(io.StringIO(decoded)))
        md_table = _rows_to_markdown_table(rows) if rows else decoded.strip()
        return validated_url, "urllib", fallback_title, md_table

    if "text/markdown" in content_type or "text/plain" in content_type:
        if "<html" not in decoded[:512].lower() and "<!doctype html" not in decoded[:512].lower():
            title = _extract_first_heading(decoded) or fallback_title
            return validated_url, "urllib", title, decoded.strip()

    title, md_text = _html_to_markdown(
        decoded,
        base_url=final_url if isinstance(final_url, str) and "://" in final_url else validated_url,
        default_title=fallback_title,
    )
    return validated_url, "urllib", title, md_text


def _ingest_local_file(raw_source: str, root: str | Path | None) -> tuple[str, str, str, str]:
    resolved_path, _ = resolve_within_root(raw_source, root)
    if not resolved_path.exists():
        raise FileNotFoundError(f"Source file not found: {resolved_path}")
    if not resolved_path.is_file():
        raise ValueError(f"Source path is not a regular file: {resolved_path}")
    if resolved_path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Source file exceeds maximum size limit ({MAX_FILE_BYTES} bytes): {resolved_path}")

    suffix = resolved_path.suffix.lower()

    if suffix == ".pdf":
        text = _try_docling(resolved_path)
        if text is not None:
            return str(resolved_path), "docling", _extract_first_heading(text) or resolved_path.stem, text
        text = _try_markitdown(resolved_path)
        if text is not None:
            return str(resolved_path), "markitdown", _extract_first_heading(text) or resolved_path.stem, text
        text = _try_pypdf(resolved_path)
        if text is not None:
            return str(resolved_path), "pypdf", _extract_first_heading(text) or resolved_path.stem, text
        raise ValueError(
            "PDF ingestion requires optional 'docling', 'markitdown', or 'pypdf' package."
        )

    if suffix in (".docx", ".xlsx", ".pptx"):
        text = _try_markitdown(resolved_path)
        if text is not None:
            return str(resolved_path), "markitdown", _extract_first_heading(text) or resolved_path.stem, text
        text = _try_docling(resolved_path)
        if text is not None:
            return str(resolved_path), "docling", _extract_first_heading(text) or resolved_path.stem, text

        if suffix == ".docx":
            title, md_text = _extract_docx_stdlib(resolved_path)
            return str(resolved_path), "stdlib-docx", title, md_text
        if suffix == ".pptx":
            title, md_text = _extract_pptx_stdlib(resolved_path)
            return str(resolved_path), "stdlib-pptx", title, md_text
        title, md_text = _extract_xlsx_stdlib(resolved_path)
        return str(resolved_path), "stdlib-xlsx", title, md_text

    if suffix in _HTML_EXTS:
        raw_html = resolved_path.read_text(encoding="utf-8", errors="replace")
        title, md_text = _html_to_markdown(raw_html, default_title=resolved_path.stem)
        return str(resolved_path), "stdlib-html", title, md_text

    if suffix in _TEXT_EXTS:
        raw_text = resolved_path.read_text(encoding="utf-8", errors="replace").strip()
        title = (_extract_first_heading(raw_text) if suffix in (".md", ".markdown") else "") or resolved_path.stem
        return str(resolved_path), "stdlib-text", title, raw_text

    if suffix == ".json":
        raw_json = resolved_path.read_text(encoding="utf-8", errors="replace")
        try:
            formatted = json.dumps(json.loads(raw_json), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            formatted = raw_json.strip()
        return str(resolved_path), "stdlib-json", resolved_path.stem, f"```json\n{formatted}\n```"

    if suffix in _CSV_EXTS:
        raw_csv = resolved_path.read_text(encoding="utf-8", errors="replace")
        delimiter = "\t" if suffix == ".tsv" else ","
        rows = list(csv.reader(io.StringIO(raw_csv), delimiter=delimiter))
        md_table = _rows_to_markdown_table(rows) if rows else raw_csv.strip()
        return str(resolved_path), "stdlib-csv", resolved_path.stem, md_table

    if suffix in _CODE_LANG_BY_EXT:
        raw_code = resolved_path.read_text(encoding="utf-8", errors="replace").strip("\r\n")
        lang = _CODE_LANG_BY_EXT[suffix]
        fence = "````" if "```" in raw_code else "```"
        return str(resolved_path), "stdlib-code", resolved_path.name, f"{fence}{lang}\n{raw_code}\n{fence}"

    raise ValueError(f"Unsupported file extension {suffix!r} for content ingestion.")


def _write_markdown_within_root(
    out_path: str | Path,
    markdown: str,
    root: str | Path | None,
) -> Path:
    resolved_out, workspace_root = resolve_within_root(out_path, root)
    policy_guard.validate_workspace_path(
        out_path,
        workspace_root,
        mode="workspace-write",
        write=True,
    )
    if resolved_out.exists() and resolved_out.is_dir():
        raise ValueError(f"Output path points to a directory: {resolved_out}")

    resolved_out.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=resolved_out.parent,
            prefix=f".{resolved_out.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(markdown)
            if markdown and not markdown.endswith("\n"):
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, resolved_out)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return resolved_out


def ingest_source(
    source: str | Path,
    out_path: str | Path | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Ingest a public http(s) URL or local file into secret-redacted, bounded Markdown."""
    if not isinstance(source, (str, Path)):
        raise ValueError("source must be a URL string or local file path")
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise ValueError("max_chars must be a positive integer")

    raw_source = str(source).strip()
    if not raw_source:
        raise ValueError("source must be non-empty")

    lower = raw_source.lower()
    if isinstance(source, str) and lower.startswith(("http://", "https://")):
        source_display, backend, title, markdown = _ingest_url(raw_source)
    elif isinstance(source, str) and _SCHEME_RE.match(raw_source):
        policy_guard.validate_url(raw_source, mode="gated-network")
        raise ValueError(f"Unsupported URL scheme in {raw_source!r}")
    else:
        source_display, backend, title, markdown = _ingest_local_file(raw_source, root)

    clean_title = policy_guard.redact_secrets(title)
    clean_md = policy_guard.redact_secrets(markdown)
    truncated = len(clean_md) > max_chars
    if truncated:
        clean_md = clean_md[:max_chars]

    written_path: str | None = None
    if out_path is not None:
        if not isinstance(out_path, (str, Path)) or not str(out_path).strip():
            raise ValueError("out_path must be a non-empty file path")
        effective_root = Path(root).resolve() if root is not None else repo_root().resolve()
        written_path = str(_write_markdown_within_root(out_path, clean_md, effective_root))

    return {
        "ok": True,
        "source": source_display,
        "backend": backend,
        "title": clean_title,
        "markdown": clean_md,
        "chars": len(clean_md),
        "truncated": truncated,
        "out_path": written_path,
    }
