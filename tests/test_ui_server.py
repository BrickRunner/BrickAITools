"""Tests for brickai.ui_server and `brickai ui` CLI command."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pytest

from brickai import __version__
from brickai.cli import main
from brickai.core.checkpoint import load_checkpoint
from brickai.core.memory import memory_record, record_instinct
from brickai.studios.web_auditor import detect_ai_slop, verify_web_ui
from brickai.ui_server import I18N, create_ui_server, render_control_plane_html, serve_ui

ROOT = Path(__file__).resolve().parents[1]


def _http_get(url: str) -> tuple[int, str, dict[str, str]]:
    with urllib.request.urlopen(url, timeout=5) as resp:
        body = resp.read().decode("utf-8")
        headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, body, headers


def _http_post_json(url: str, payload: dict[str, object]) -> tuple[int, dict[str, object]]:
    raw = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Content-Length": str(len(raw)),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_render_control_plane_html_passes_strict_ai_slop_and_static_audit(
    tmp_path: Path,
) -> None:
    html_doc = render_control_plane_html()

    assert "<title>" in html_doc
    assert "<main" in html_doc
    assert "#09090b" in html_doc
    assert "#f5f5f4" in html_doc
    assert "#ea580c" in html_doc
    assert "tabular-nums" in html_doc
    assert "@media (prefers-reduced-motion: reduce)" in html_doc
    assert f"v{__version__}" in html_doc

    slop_defects = detect_ai_slop(html_doc, strict_design=True)
    assert slop_defects == []

    site_dir = tmp_path / "control-plane-static"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(html_doc, encoding="utf-8")

    with patch("brickai.studios.web_auditor._try_playwright_audit", return_value=None):
        audit_res = verify_web_ui(site_dir, root=tmp_path, strict_design=True)
    assert audit_res["ok"] is True
    assert audit_res["defects"] == []


def test_ui_server_endpoints_and_confinement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))

    workspace = tmp_path / "workspace"
    workspace.mkdir()

    memory_record(
        kind="adr",
        title="Local Control Plane ADR",
        content="Use ThreadingHTTPServer with strict root confinement.",
        tags=["ui", "control-plane"],
        root=workspace,
    )
    record_instinct(
        title="Global Dieter Rams Token Instinct",
        content="Prefer 1px hairline grids with obsidian and paper surfaces.",
        tags=["design", "hairline"],
        global_root=fake_home,
    )

    server = create_ui_server(host="127.0.0.1", port=0, root=workspace)
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # 1. GET /
        status, html_body, headers = _http_get(f"{base_url}/")
        assert status == 200
        assert "text/html" in headers.get("content-type", "")
        assert "<main" in html_body
        assert "BrickAITools Control Plane" in html_body

        # 2. GET /api/status
        status, status_raw, _ = _http_get(f"{base_url}/api/status")
        assert status == 200
        status_payload = json.loads(status_raw)
        assert status_payload["ok"] is True
        from brickai import __version__

        assert status_payload["version"] == __version__
        assert status_payload["resource_count"] > 0
        assert isinstance(status_payload["doctor"], dict)
        assert status_payload["doctor"]["python"]["supported"] is True
        assert status_payload["checkpoints"] == []

        # 3. GET /api/resources?q=...
        _, all_res_raw, _ = _http_get(f"{base_url}/api/resources")
        all_res = json.loads(all_res_raw)
        assert all_res["ok"] is True
        assert all_res["count"] == status_payload["resource_count"]

        _, filtered_raw, _ = _http_get(f"{base_url}/api/resources?q=playwright")
        filtered_res = json.loads(filtered_raw)
        assert filtered_res["ok"] is True
        assert 0 < filtered_res["count"] < all_res["count"]
        assert any("playwright" in json.dumps(item).lower() for item in filtered_res["resources"])

        # 4. GET /api/memory?q=... (local + global merge)
        q_local = urllib.parse.quote("ThreadingHTTPServer")
        _, local_mem_raw, _ = _http_get(f"{base_url}/api/memory?q={q_local}")
        local_mem = json.loads(local_mem_raw)
        assert local_mem["ok"] is True
        assert local_mem["include_global"] is True
        assert local_mem["count"] >= 1
        assert local_mem["results"][0]["origin"] == "local"

        q_global = urllib.parse.quote("Dieter Rams")
        _, global_mem_raw, _ = _http_get(f"{base_url}/api/memory?q={q_global}")
        global_mem = json.loads(global_mem_raw)
        assert global_mem["ok"] is True
        assert global_mem["count"] >= 1
        assert any(row.get("origin") == "global" for row in global_mem["results"])

        # 5. POST /api/checkpoint valid save
        cp_code, cp_payload = _http_post_json(
            f"{base_url}/api/checkpoint",
            {
                "task_id": "ui-cp-01",
                "spec_approved": True,
                "spec_summary": "Verified Control Plane API",
                "phase": "verification",
                "agent": "codex",
                "status": "in_progress",
                "next_steps": ["ship v3.0.0"],
                "artifacts": ["brickai/ui_server.py"],
            },
        )
        assert cp_code == 200
        assert cp_payload["ok"] is True
        assert cp_payload["checkpoint"]["task_id"] == "ui-cp-01"
        assert cp_payload["checkpoint"]["spec_approved"] is True

        on_disk = load_checkpoint("ui-cp-01", root=workspace)
        assert on_disk is not None
        assert on_disk["spec_summary"] == "Verified Control Plane API"

        # Status now reflects saved checkpoint
        _, status_after_raw, _ = _http_get(f"{base_url}/api/status")
        status_after = json.loads(status_after_raw)
        assert len(status_after["checkpoints"]) == 1
        assert status_after["checkpoints"][0]["task_id"] == "ui-cp-01"

        # 6. POST /api/checkpoint rejects invalid / traversal task_id
        bad_code, bad_payload = _http_post_json(
            f"{base_url}/api/checkpoint",
            {"task_id": "../escape", "status": "in_progress"},
        )
        assert bad_code == 400
        assert bad_payload["ok"] is False

        # 7. POST /api/checkpoint confines symlinked .brickai outside root
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()
        escaped_ws = tmp_path / "escaped_ws"
        escaped_ws.mkdir()
        (escaped_ws / ".brickai").symlink_to(outside_dir, target_is_directory=True)
        escaped_srv = create_ui_server(host="127.0.0.1", port=0, root=escaped_ws)
        escaped_port = escaped_srv.server_address[1]
        escaped_thread = threading.Thread(target=escaped_srv.serve_forever, daemon=True)
        escaped_thread.start()
        try:
            esc_code, esc_payload = _http_post_json(
                f"http://127.0.0.1:{escaped_port}/api/checkpoint",
                {"task_id": "escape-test"},
            )
            assert esc_code == 403
            assert esc_payload["ok"] is False
            assert esc_payload["code"] == "PATH_OUTSIDE_WORKSPACE"
        finally:
            escaped_srv.shutdown()
            escaped_srv.server_close()
            escaped_thread.join(timeout=2)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_cli_ui_dump_html_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    rc_html = main(["ui", "--dump-html"])
    assert rc_html == 0
    html_out = capsys.readouterr().out
    assert "<main" in html_out
    assert "BrickAITools Control Plane" in html_out
    assert detect_ai_slop(html_out, strict_design=True) == []

    rc_json = main(["ui", "--dump-html", "--json"])
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    from brickai import __version__

    assert payload["version"] == __version__
    assert "<main" in payload["html"]

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "brickai.cli", "--version"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    from brickai import __version__

    assert proc.stdout.strip() == f"brickai {__version__}"


def test_serve_ui_clean_lifecycle(tmp_path: Path) -> None:
    with (
        patch("brickai.ui_server.webbrowser.open") as mock_open,
        patch("brickai.ui_server._ControlPlaneHTTPServer.serve_forever", side_effect=KeyboardInterrupt),
    ):
        rc = serve_ui(host="127.0.0.1", port=0, open_browser=False, root=tmp_path)
    assert rc == 0
    mock_open.assert_not_called()


def test_control_plane_bilingual_en_ru_i18n_and_no_ai_slop() -> None:
    html_doc = render_control_plane_html()

    # Zero AI-slop gate
    assert detect_ai_slop(html_doc, strict_design=True) == []

    # Topbar language toggle + localStorage persistence key
    assert 'id="lang-toggle"' in html_doc
    assert "EN" in html_doc and "RU" in html_doc
    assert "brickai_ui_lang" in html_doc
    assert "localStorage" in html_doc

    # I18N dict parity between EN and RU and required tabs/panels
    assert set(I18N.keys()) == {"en", "ru"}
    assert set(I18N["en"].keys()) == set(I18N["ru"].keys())
    expected_tabs = {
        "tabs.overview": ("Overview", "Обзор"),
        "tabs.doctor": ("Doctor", "Диагностика"),
        "tabs.catalog": ("Catalog", "Каталог"),
        "tabs.memory": ("Memory", "Память"),
        "tabs.checkpoints": ("Checkpoints", "Чекпоинты"),
        "tabs.studios": ("Studios", "Студии"),
    }
    for key, (en_val, ru_val) in expected_tabs.items():
        assert I18N["en"][key] == en_val
        assert I18N["ru"][key] == ru_val
        assert f'data-i18n="{key}"' in html_doc

    # Inline I18N JSON embedded in <script> matches module I18N
    match = re.search(r"const\s+I18N\s*=\s*(\{[\s\S]*?\})\s*;", html_doc)
    assert match is not None
    embedded_i18n = json.loads(match.group(1))
    assert embedded_i18n == I18N

    # Every data-i18n* attribute in rendered HTML resolves to non-empty EN and RU strings
    bound_keys = set(re.findall(r'data-i18n(?:-[a-z-]+)?="([^"]+)"', html_doc))
    assert len(bound_keys) >= 40
    for key in bound_keys:
        assert key in I18N["en"] and I18N["en"][key].strip()
        assert key in I18N["ru"] and I18N["ru"][key].strip()

    # Key form labels, buttons, headings, and empty states are translated
    for key in (
        "brand.title",
        "action.refresh",
        "action.copy",
        "panel.doctor.title",
        "panel.catalog.title",
        "panel.checkpoints.title",
        "panel.memory.title",
        "panel.studios.title",
        "checkpoints.form.task_id",
        "checkpoints.form.summary",
        "checkpoints.form.submit",
        "checkpoints.empty",
        "catalog.loading",
        "catalog.empty",
        "memory.empty_initial",
        "memory.empty_no_match",
    ):
        assert I18N["en"][key] != I18N["ru"][key]
