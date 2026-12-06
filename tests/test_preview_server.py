"""Tests for brickai.preview_server, packages/create-brickai, and release workflow."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pytest

from brickai.preview_server import (
    compute_dir_mtime,
    create_preview_server,
    inject_hot_reload_script,
    serve_preview,
)

ROOT = Path(__file__).resolve().parents[1]
CREATE_BRICKAI_DIR = ROOT / "packages" / "create-brickai"
CREATE_BRICKAI_BIN = CREATE_BRICKAI_DIR / "bin" / "create-brickai.mjs"
CREATE_BRICKAI_PKG = CREATE_BRICKAI_DIR / "package.json"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"


def _http_get_raw(host: str, port: int, path: str) -> tuple[int, bytes, dict[str, str]]:
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, body, headers
    finally:
        conn.close()


def test_inject_hot_reload_script_targets_body_html_and_fragment() -> None:
    full_html = "<!doctype html><html><body><h1>Hi</h1></body></html>"
    injected = inject_hot_reload_script(full_html, interval_ms=500)
    assert "/__brickai_mtime" in injected
    assert ", 500);" in injected
    assert injected.index("data-brickai-hot-reload") < injected.index("</body>")
    assert inject_hot_reload_script(injected, interval_ms=500) == injected

    no_body = "<html><h1>No Body</h1></html>"
    injected_no_body = inject_hot_reload_script(no_body)
    assert injected_no_body.index("data-brickai-hot-reload") < injected_no_body.index("</html>")

    fragment = "<main>Fragment</main>"
    injected_fragment = inject_hot_reload_script(fragment)
    assert injected_fragment.startswith("<main>Fragment</main>")
    assert "/__brickai_mtime" in injected_fragment

    for bad_interval in (0, -5, True):
        with pytest.raises(ValueError, match="interval_ms"):
            inject_hot_reload_script(full_html, interval_ms=bad_interval)  # type: ignore[arg-type]


def test_compute_dir_mtime_tracks_files_and_ignores_symlinks(tmp_path: Path) -> None:
    site = tmp_path / "site"
    site.mkdir()
    assert compute_dir_mtime(site) == 0.0
    assert compute_dir_mtime(tmp_path / "nonexistent") == 0.0

    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    os.utime(outside, (1_900_000_000, 1_900_000_000))
    (site / "link.txt").symlink_to(outside)
    assert compute_dir_mtime(site) == 0.0

    nested = site / "assets"
    nested.mkdir()
    index = site / "index.html"
    style = nested / "style.css"
    index.write_text("<h1>Hello</h1>", encoding="utf-8")
    os.utime(index, (1_700_000_000, 1_700_000_000))
    assert compute_dir_mtime(site) == pytest.approx(1_700_000_000.0)

    style.write_text("body { color: #000; }", encoding="utf-8")
    os.utime(style, (1_800_000_000, 1_800_000_000))
    assert compute_dir_mtime(site) == pytest.approx(1_800_000_000.0)


def test_create_preview_server_serves_index_hot_reload_and_mtime(tmp_path: Path) -> None:
    site = tmp_path / "dist"
    site.mkdir()
    index_file = site / "index.html"
    index_file.write_text("<html><body><h1>Preview</h1></body></html>", encoding="utf-8")
    js_file = site / "app.js"
    js_file.write_text("console.log('ok');", encoding="utf-8")

    server = create_preview_server(site, host="127.0.0.1", port=0, root=tmp_path)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            html_body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "text/html" in resp.headers.get("Content-Type", "")
            assert resp.headers.get("Cache-Control") == "no-store"
        assert "<h1>Preview</h1>" in html_body
        assert "/__brickai_mtime" in html_body
        assert "window.location.reload()" in html_body

        status_js, js_body, js_headers = _http_get_raw("127.0.0.1", port, "/app.js")
        assert status_js == 200
        assert "javascript" in js_headers.get("content-type", "")
        assert js_body.decode("utf-8") == "console.log('ok');"

        status_m1, m1_body, m1_headers = _http_get_raw("127.0.0.1", port, "/__brickai_mtime")
        assert status_m1 == 200
        assert "application/json" in m1_headers.get("content-type", "")
        mtime_1 = json.loads(m1_body.decode("utf-8"))["mtime"]
        assert isinstance(mtime_1, float)
        assert mtime_1 > 0

        new_mtime = max(mtime_1, time.time()) + 5.0
        os.utime(index_file, (new_mtime, new_mtime))
        status_m2, m2_body, _ = _http_get_raw("127.0.0.1", port, "/__brickai_mtime")
        assert status_m2 == 200
        mtime_2 = json.loads(m2_body.decode("utf-8"))["mtime"]
        assert mtime_2 > mtime_1

        status_404, _, _ = _http_get_raw("127.0.0.1", port, "/does-not-exist.html")
        assert status_404 == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_create_preview_server_fallbacks_and_manifest_mtime(tmp_path: Path) -> None:
    storyboard_dir = tmp_path / "video-dist"
    storyboard_dir.mkdir()
    (storyboard_dir / "storyboard.html").write_text(
        "<html><body><main>Storyboard</main></body></html>",
        encoding="utf-8",
    )
    manifest = tmp_path / "video.manifest.json"
    manifest.write_text('{"title": "demo"}\n', encoding="utf-8")
    os.utime(manifest, (2_000_000_000, 2_000_000_000))

    srv_sb = create_preview_server(
        storyboard_dir,
        host="127.0.0.1",
        port=0,
        manifest_path=manifest,
        root=tmp_path,
    )
    port_sb = srv_sb.server_address[1]
    t_sb = threading.Thread(target=srv_sb.serve_forever, daemon=True)
    t_sb.start()
    try:
        status, body, _ = _http_get_raw("127.0.0.1", port_sb, "/")
        assert status == 200
        text = body.decode("utf-8")
        assert "<main>Storyboard</main>" in text
        assert "/__brickai_mtime" in text

        _, m_body, _ = _http_get_raw("127.0.0.1", port_sb, "/__brickai_mtime")
        assert json.loads(m_body.decode("utf-8"))["mtime"] >= 2_000_000_000.0
    finally:
        srv_sb.shutdown()
        srv_sb.server_close()
        t_sb.join(timeout=2)

    deck_dir = tmp_path / "deck-dist"
    deck_dir.mkdir()
    (deck_dir / "deck.html").write_text("<html><body>Deck</body></html>", encoding="utf-8")
    srv_deck = create_preview_server(deck_dir, host="127.0.0.1", port=0)
    port_deck = srv_deck.server_address[1]
    t_deck = threading.Thread(target=srv_deck.serve_forever, daemon=True)
    t_deck.start()
    try:
        status, body, _ = _http_get_raw("127.0.0.1", port_deck, "/")
        assert status == 200
        assert "Deck" in body.decode("utf-8")
        assert "/__brickai_mtime" in body.decode("utf-8")
    finally:
        srv_deck.shutdown()
        srv_deck.server_close()
        t_deck.join(timeout=2)


def test_preview_server_path_traversal_protection(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    site = workspace / "dist"
    site.mkdir()
    (site / "index.html").write_text("<html><body>Safe</body></html>", encoding="utf-8")
    (site / "sub").mkdir()

    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("TOP_SECRET", encoding="utf-8")

    with pytest.raises(ValueError, match="outside workspace root"):
        create_preview_server(outside, port=0, root=workspace)

    with pytest.raises(ValueError, match="outside workspace root"):
        create_preview_server("../outside", port=0, root=workspace)

    escaped_dir = workspace / "escaped_dir"
    escaped_dir.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="outside workspace root"):
        create_preview_server(escaped_dir, port=0, root=workspace)

    with pytest.raises(ValueError, match="outside workspace root"):
        create_preview_server(site, port=0, manifest_path=secret, root=workspace)

    (site / "leak.txt").symlink_to(secret)
    server = create_preview_server(site, host="127.0.0.1", port=0, root=workspace)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for probe in (
            "/../secret.txt",
            "/../../outside/secret.txt",
            "/%2e%2e/secret.txt",
            "/%2e%2e/%2e%2e/outside/secret.txt",
            "/sub/../../secret.txt",
            "/..\\secret.txt",
            "/leak.txt",
        ):
            status, body, _ = _http_get_raw("127.0.0.1", port, probe)
            assert status == 403, f"Expected 403 for {probe}, got {status}"
            assert b"TOP_SECRET" not in body
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_serve_preview_clean_lifecycle(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html><body>Hi</body></html>", encoding="utf-8")
    with (
        patch("brickai.preview_server.webbrowser.open") as mock_open,
        patch("brickai.preview_server._PreviewHTTPServer.serve_forever", side_effect=KeyboardInterrupt),
    ):
        rc = serve_preview(tmp_path, host="127.0.0.1", port=0, open_browser=False)
    assert rc == 0
    mock_open.assert_not_called()


def test_create_brickai_wrapper_syntax_metadata_and_forwarding(tmp_path: Path) -> None:
    pkg = json.loads(CREATE_BRICKAI_PKG.read_text(encoding="utf-8"))
    assert pkg["name"] == "create-brickai"
    assert pkg["version"] == "5.0.0"
    assert pkg["type"] == "module"
    assert pkg["bin"] == {"create-brickai": "./bin/create-brickai.mjs"}

    source_text = CREATE_BRICKAI_BIN.read_text(encoding="utf-8")
    assert "shell: false" in source_text
    assert "shell: true" not in source_text

    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in PATH")

    syntax_proc = subprocess.run(
        [node_bin, "--check", str(CREATE_BRICKAI_BIN)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert syntax_proc.returncode == 0, syntax_proc.stderr

    ver_proc = subprocess.run(
        [node_bin, str(CREATE_BRICKAI_BIN), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ver_proc.returncode == 0
    assert "5.0.0" in ver_proc.stdout

    help_proc = subprocess.run(
        [node_bin, str(CREATE_BRICKAI_BIN), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_proc.returncode == 0
    assert "--profile" in help_proc.stdout
    assert "--host" in help_proc.stdout

    # Test argument forwarding via a safe mock `brickai` executable on PATH.
    shim_dir = tmp_path / "shim_bin"
    shim_dir.mkdir()
    shim = shim_dir / "brickai"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "if sys.argv[1:] == ['--version']:\n"
        "    print('brickai 3.0.0')\n"
        "    raise SystemExit(0)\n"
        "print(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)

    env = dict(os.environ)
    env["PATH"] = f"{shim_dir}{os.pathsep}{env.get('PATH', '')}"
    fwd_proc = subprocess.run(
        [
            node_bin,
            str(CREATE_BRICKAI_BIN),
            "--host",
            "claude",
            "--profile",
            "fullstack",
            "--dry-run",
            "--apply",
            "--target",
            str(tmp_path),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert fwd_proc.returncode == 0, fwd_proc.stderr
    assert json.loads(fwd_proc.stdout) == [
        "init",
        "--host",
        "claude",
        "--profile",
        "fullstack",
        "--dry-run",
        "--apply",
        "--target",
        str(tmp_path),
    ]


def test_release_workflow_valid() -> None:
    assert RELEASE_WORKFLOW.is_file()
    text = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert '"v*"' in text or "'v*'" in text or "v*" in text
    assert "ruby -c Formula/brickai.rb" in text
    assert "pytest -q" in text
    assert "sha256sum" in text
    assert "--wheel" in text
    assert "--sdist" in text

    try:
        import yaml
    except ImportError:
        return
    parsed = yaml.safe_load(text)
    assert isinstance(parsed, dict)
    on_block = parsed.get("on", parsed.get(True, {}))
    assert on_block["push"]["tags"] == ["v*"]
