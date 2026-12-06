"""Live static preview server with mtime hot-reload and workspace confinement."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from brickai.core.paths import resolve_within_root

_HOT_RELOAD_MARKER = "data-brickai-hot-reload"
_BODY_CLOSE_RE = re.compile(r"</body>", re.IGNORECASE)
_HTML_CLOSE_RE = re.compile(r"</html>", re.IGNORECASE)

_EXTRA_MIME_TYPES: dict[str, str] = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".wasm": "application/wasm",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}

_DEFAULT_INDEX_CANDIDATES = ("index.html", "storyboard.html", "deck.html")


def inject_hot_reload_script(html_text: str, interval_ms: int = 1000) -> str:
    """Inject a lightweight polling hot-reload script into an HTML document."""
    if isinstance(interval_ms, bool) or not isinstance(interval_ms, int) or interval_ms <= 0:
        raise ValueError("interval_ms must be a positive integer")
    if _HOT_RELOAD_MARKER in html_text:
        return html_text

    script = (
        f'<script {_HOT_RELOAD_MARKER}="true">\n'
        "(function () {\n"
        "  var lastMtime = null;\n"
        "  window.setInterval(function () {\n"
        '    fetch("/__brickai_mtime", { cache: "no-store" })\n'
        "      .then(function (resp) { return resp && resp.ok ? resp.json() : null; })\n"
        "      .then(function (data) {\n"
        '        if (!data || typeof data.mtime !== "number") return;\n'
        "        if (lastMtime === null) {\n"
        "          lastMtime = data.mtime;\n"
        "          return;\n"
        "        }\n"
        "        if (data.mtime !== lastMtime) {\n"
        "          window.location.reload();\n"
        "        }\n"
        "      })\n"
        "      .catch(function () {});\n"
        f"  }}, {interval_ms});\n"
        "})();\n"
        "</script>\n"
    )

    body_matches = list(_BODY_CLOSE_RE.finditer(html_text))
    if body_matches:
        idx = body_matches[-1].start()
        return html_text[:idx] + script + html_text[idx:]

    html_matches = list(_HTML_CLOSE_RE.finditer(html_text))
    if html_matches:
        idx = html_matches[-1].start()
        return html_text[:idx] + script + html_text[idx:]

    sep = "" if not html_text or html_text.endswith("\n") else "\n"
    return html_text + sep + script


def compute_dir_mtime(directory: Path) -> float:
    """Return the maximum ``st_mtime`` across regular files in ``directory``."""
    root_dir = Path(directory)
    if not root_dir.is_dir():
        return 0.0

    max_mtime = 0.0
    for current, dirs, files in os.walk(root_dir, followlinks=False):
        dirs[:] = [d for d in dirs if d != ".git"]
        current_path = Path(current)
        for name in files:
            candidate = current_path / name
            if candidate.is_symlink():
                continue
            try:
                st = candidate.stat()
            except OSError:
                continue
            if float(st.st_mtime) > max_mtime:
                max_mtime = float(st.st_mtime)
    return max_mtime


def _guess_content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _EXTRA_MIME_TYPES:
        return _EXTRA_MIME_TYPES[suffix]
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed:
        if guessed.startswith("text/") and "charset=" not in guessed:
            return f"{guessed}; charset=utf-8"
        return guessed
    return "application/octet-stream"


class _PreviewHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        request_handler_class: type[BaseHTTPRequestHandler],
        *,
        preview_dir: Path,
        workspace_root: Path,
        manifest_path: Path | None = None,
    ) -> None:
        self.preview_dir = preview_dir
        self.workspace_root = workspace_root
        self.manifest_path = manifest_path
        super().__init__(server_address, request_handler_class)


class _PreviewHandler(BaseHTTPRequestHandler):
    server: _PreviewHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _current_mtime(self) -> float:
        mtime = compute_dir_mtime(self.server.preview_dir)
        manifest = self.server.manifest_path
        if manifest is not None and not manifest.is_symlink() and manifest.is_file():
            try:
                mtime = max(mtime, float(manifest.stat().st_mtime))
            except OSError:
                pass
        return mtime

    def _send_bytes(
        self,
        body: bytes,
        *,
        content_type: str,
        status: int = HTTPStatus.OK,
        send_body: bool = True,
    ) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def _send_json(
        self,
        payload: dict[str, Any],
        status: int = HTTPStatus.OK,
        *,
        send_body: bool = True,
    ) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            encoded,
            content_type="application/json; charset=utf-8",
            status=status,
            send_body=send_body,
        )

    def _resolve_static_target(self, url_path: str) -> tuple[Path | None, int, dict[str, Any] | None]:
        decoded = urllib.parse.unquote(url_path)
        if "\x00" in decoded or "\\" in decoded:
            return (
                None,
                int(HTTPStatus.FORBIDDEN),
                {"ok": False, "code": "PATH_OUTSIDE_WORKSPACE", "message": "Invalid path."},
            )

        segments = [part for part in decoded.split("/") if part not in ("", ".")]
        if ".." in segments:
            return (
                None,
                int(HTTPStatus.FORBIDDEN),
                {
                    "ok": False,
                    "code": "PATH_OUTSIDE_WORKSPACE",
                    "message": "Path traversal is not permitted.",
                },
            )

        preview_dir = self.server.preview_dir
        if not segments:
            for candidate_name in _DEFAULT_INDEX_CANDIDATES:
                try:
                    resolved, _ = resolve_within_root(candidate_name, preview_dir)
                except ValueError as exc:
                    return (
                        None,
                        int(HTTPStatus.FORBIDDEN),
                        {"ok": False, "code": "PATH_OUTSIDE_WORKSPACE", "message": str(exc)},
                    )
                if resolved.is_file():
                    return resolved, int(HTTPStatus.OK), None
            return (
                None,
                int(HTTPStatus.NOT_FOUND),
                {
                    "ok": False,
                    "code": "NOT_FOUND",
                    "message": "No index.html, storyboard.html, or deck.html found.",
                },
            )

        rel_path = "/".join(segments)
        try:
            resolved, _ = resolve_within_root(rel_path, preview_dir)
        except ValueError as exc:
            return (
                None,
                int(HTTPStatus.FORBIDDEN),
                {"ok": False, "code": "PATH_OUTSIDE_WORKSPACE", "message": str(exc)},
            )

        if resolved.is_dir():
            try:
                index_file, _ = resolve_within_root(resolved / "index.html", preview_dir)
            except ValueError as exc:
                return (
                    None,
                    int(HTTPStatus.FORBIDDEN),
                    {"ok": False, "code": "PATH_OUTSIDE_WORKSPACE", "message": str(exc)},
                )
            if index_file.is_file():
                return index_file, int(HTTPStatus.OK), None
            return (
                None,
                int(HTTPStatus.NOT_FOUND),
                {"ok": False, "code": "NOT_FOUND", "message": f"Directory index not found: {url_path}"},
            )

        if not resolved.is_file():
            return (
                None,
                int(HTTPStatus.NOT_FOUND),
                {"ok": False, "code": "NOT_FOUND", "message": f"File not found: {url_path}"},
            )

        return resolved, int(HTTPStatus.OK), None

    def _handle_request(self, *, send_body: bool) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path

        if route == "/__brickai_mtime":
            self._send_json({"mtime": self._current_mtime()}, HTTPStatus.OK, send_body=send_body)
            return

        target, status, error_payload = self._resolve_static_target(route)
        if target is None:
            self._send_json(
                error_payload or {"ok": False, "code": "NOT_FOUND", "message": "Not found."},
                status,
                send_body=send_body,
            )
            return

        suffix = target.suffix.lower()
        if suffix in (".html", ".htm"):
            raw_text = target.read_text(encoding="utf-8", errors="replace")
            injected = inject_hot_reload_script(raw_text)
            self._send_bytes(
                injected.encode("utf-8"),
                content_type="text/html; charset=utf-8",
                status=HTTPStatus.OK,
                send_body=send_body,
            )
            return

        data = target.read_bytes()
        self._send_bytes(
            data,
            content_type=_guess_content_type(target),
            status=HTTPStatus.OK,
            send_body=send_body,
        )

    def do_GET(self) -> None:  # noqa: N802
        self._handle_request(send_body=True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle_request(send_body=False)


def create_preview_server(
    directory: str | Path,
    host: str = "127.0.0.1",
    port: int = 4173,
    manifest_path: str | Path | None = None,
    root: str | Path | None = None,
) -> ThreadingHTTPServer:
    """Create a confined static preview server with mtime hot-reload."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty string")
    if isinstance(port, bool) or not isinstance(port, int) or not (0 <= port <= 65535):
        raise ValueError("port must be an integer between 0 and 65535")

    if root is not None:
        workspace_root = Path(root).resolve()
        if not workspace_root.is_dir():
            raise ValueError(f"Workspace root is not an existing directory: {workspace_root}")
        resolved_dir, workspace_root = resolve_within_root(directory, workspace_root)
    else:
        candidate_dir = Path(directory).resolve()
        resolved_dir, workspace_root = resolve_within_root(candidate_dir, candidate_dir)

    if not resolved_dir.is_dir():
        raise ValueError(f"Preview directory is not an existing directory: {resolved_dir}")

    resolved_manifest: Path | None = None
    if manifest_path is not None:
        if root is not None:
            resolved_manifest, _ = resolve_within_root(manifest_path, workspace_root)
        else:
            raw_manifest = Path(manifest_path)
            if raw_manifest.is_absolute():
                resolved_manifest = raw_manifest.resolve()
            elif (resolved_dir / raw_manifest).exists():
                resolved_manifest = (resolved_dir / raw_manifest).resolve()
            else:
                resolved_manifest = (Path.cwd() / raw_manifest).resolve()

    return _PreviewHTTPServer(
        (host.strip(), port),
        _PreviewHandler,
        preview_dir=resolved_dir,
        workspace_root=workspace_root,
        manifest_path=resolved_manifest,
    )


def serve_preview(
    directory: str | Path = ".",
    host: str = "127.0.0.1",
    port: int = 4173,
    open_browser: bool = True,
    manifest_path: str | Path | None = None,
    root: str | Path | None = None,
) -> int:
    """Start the local BrickAITools live preview server and block until interrupted."""
    server = create_preview_server(
        directory=directory,
        host=host,
        port=port,
        manifest_path=manifest_path,
        root=root,
    )
    actual_host, actual_port = server.server_address[:2]
    browser_host = "127.0.0.1" if actual_host in ("0.0.0.0", "::", "") else str(actual_host)
    url = f"http://{browser_host}:{actual_port}/"
    print(
        f"BrickAITools preview server listening at {url} (serving {server.preview_dir})",
        flush=True,
    )

    if open_browser:
        timer = threading.Timer(0.15, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
