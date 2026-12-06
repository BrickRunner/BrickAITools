"""Tests for brickai.studios.asset_bridges (Figma tokens + Blender GLB bridges)."""

from __future__ import annotations

import ast
import json
import struct
from pathlib import Path

import pytest

from brickai.studios.asset_bridges import (
    attach_blender_glb,
    generate_blender_export_script,
    import_figma_tokens,
    sync_figma_mcp_variables,
)
from brickai.studios.video_builder import validate_video_manifest
from brickai.studios.web_builder import REQUIRED_PRESET_TOKENS, validate_site_manifest


def _make_minimal_glb_bytes() -> bytes:
    """Create a valid minimal binary glTF 2.0 (.glb) header + empty JSON chunk."""
    json_bytes = b'{"asset":{"version":"2.0"}} '
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    total_len = 12 + 8 + len(json_bytes)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    chunk_header = struct.pack("<II", len(json_bytes), 0x4E4F534A)
    return header + chunk_header + json_bytes


def test_import_figma_tokens_dtcg_format_and_write(tmp_path: Path) -> None:
    dtcg_tokens = {
        "palette": {
            "obsidian": {"$type": "color", "$value": "#080b12"},
            "cobalt": {"$type": "color", "$value": "#38bdf8"},
        },
        "color": {
            "bg": {"$type": "color", "$value": "{palette.obsidian}"},
            "surface": {"$type": "color", "$value": "#111827"},
            "fg": {"$type": "color", "$value": "#f8fafc"},
            "muted": {"$type": "color", "$value": "#94a3b8"},
            "accent": {"$type": "color", "$value": "{palette.cobalt}"},
        },
        "fontFamily": {
            "display": {"$type": "fontFamily", "$value": ["Space Grotesk", "Inter", "sans-serif"]},
            "body": {"$type": "fontFamily", "$value": ["Inter", "sans-serif"]},
        },
        "borderRadius": {
            "md": {"$type": "dimension", "$value": {"value": 14, "unit": "px"}},
        },
    }

    presets_dir = tmp_path / "presets"
    res = import_figma_tokens(
        dtcg_tokens,
        name="Obsidian Cobalt",
        out_dir=presets_dir,
        root=tmp_path,
    )

    assert res["ok"] is True
    assert res["name"] == "Obsidian Cobalt"
    assert res["id"] == "obsidian-cobalt"
    assert res["theme"] == "dark"

    tokens = res["tokens"]
    for req_key in REQUIRED_PRESET_TOKENS:
        assert req_key in tokens and str(tokens[req_key]).strip()
    assert any("clamp(" in str(val) for val in tokens.values())

    assert tokens["--bg"] == "#080b12"
    assert tokens["--surface"] == "#111827"
    assert tokens["--fg"] == "#f8fafc"
    assert tokens["--muted"] == "#94a3b8"
    assert tokens["--accent"] == "#38bdf8"
    assert '"Space Grotesk"' in tokens["--font-display"]
    assert "Inter" in tokens["--font-body"]
    assert tokens["--radius"] == "14px"

    out_path = Path(res["out_path"])
    assert out_path == (presets_dir / "Obsidian Cobalt.json").resolve()
    assert out_path.is_file()
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written["tokens"] == tokens


def test_import_figma_tokens_figma_variables_collections(tmp_path: Path) -> None:
    figma_vars = {
        "collections": [
            {
                "name": "Brand Light",
                "defaultModeId": "light",
                "modes": [{"modeId": "light", "name": "Light"}],
                "variables": [
                    {
                        "id": "v1",
                        "name": "color/bg",
                        "resolvedType": "COLOR",
                        "valuesByMode": {"light": {"r": 0.98, "g": 0.98, "b": 0.97, "a": 1}},
                    },
                    {
                        "id": "v2",
                        "name": "color/surface",
                        "resolvedType": "COLOR",
                        "valuesByMode": {"light": {"r": 1.0, "g": 1.0, "b": 1.0, "a": 1}},
                    },
                    {
                        "id": "v3",
                        "name": "color/fg",
                        "resolvedType": "COLOR",
                        "valuesByMode": {"light": {"r": 0.07, "g": 0.07, "b": 0.08, "a": 1}},
                    },
                    {
                        "id": "v4",
                        "name": "color/accent",
                        "resolvedType": "COLOR",
                        "valuesByMode": {"light": {"type": "VARIABLE_ALIAS", "id": "v5"}},
                    },
                    {
                        "id": "v5",
                        "name": "palette/coral",
                        "resolvedType": "COLOR",
                        "valuesByMode": {"light": {"r": 0.8, "g": 0.2, "b": 0.1, "a": 1}},
                    },
                    {
                        "id": "v6",
                        "name": "fontFamily/display",
                        "resolvedType": "STRING",
                        "valuesByMode": {"light": "Plus Jakarta Sans"},
                    },
                    {
                        "id": "v7",
                        "name": "fontFamily/body",
                        "resolvedType": "STRING",
                        "valuesByMode": {"light": "Inter"},
                    },
                    {
                        "id": "v8",
                        "name": "radius/card",
                        "resolvedType": "FLOAT",
                        "valuesByMode": {"light": 10},
                    },
                ],
            }
        ]
    }
    src_file = tmp_path / "figma-variables.json"
    src_file.write_text(json.dumps(figma_vars), encoding="utf-8")

    res = import_figma_tokens(src_file, name="brand-light", root=tmp_path)
    assert res["ok"] is True
    assert res["theme"] == "light"
    assert res["tokens"]["--bg"] == "#fafaf7"
    assert res["tokens"]["--surface"] == "#ffffff"
    assert res["tokens"]["--fg"] == "#121214"
    assert res["tokens"]["--accent"] == "#cc331a"
    assert "Plus Jakarta Sans" in res["tokens"]["--font-display"]
    assert res["tokens"]["--font-body"] == "Inter"
    assert res["tokens"]["--radius"] == "10px"


def test_import_figma_tokens_rejects_escape_and_bad_name(tmp_path: Path) -> None:
    tokens = {"color": {"bg": "#ffffff", "accent": "#2563eb"}}
    with pytest.raises(ValueError, match="outside workspace root"):
        import_figma_tokens(tokens, name="theme", out_dir="../escape-dir", root=tmp_path)

    with pytest.raises(ValueError, match="outside workspace root"):
        import_figma_tokens("../outside.json", name="theme", root=tmp_path)

    with pytest.raises(ValueError, match="path separators"):
        import_figma_tokens(tokens, name="../bad-name", out_dir=tmp_path, root=tmp_path)

    with pytest.raises(ValueError, match="No design tokens"):
        import_figma_tokens({}, name="empty", root=tmp_path)


def test_import_figma_tokens_plain_dict_and_json_string(tmp_path: Path) -> None:
    plain_json = json.dumps(
        {
            "color": {
                "bg": "#10141f",
                "surface": "#182030",
                "fg": "#eef2ff",
                "muted": "#94a3b8",
                "accent": "#6366f1",
            },
            "fontFamily": {"display": "Geist", "body": "Inter"},
            "radius": "6px",
        }
    )
    res = import_figma_tokens(plain_json, name="indigo-ui", out_dir=tmp_path, root=tmp_path)
    assert res["ok"] is True
    assert res["tokens"]["--bg"] == "#10141f"
    assert res["tokens"]["--accent"] == "#6366f1"
    assert res["tokens"]["--font-display"] == "Geist"
    assert res["tokens"]["--radius"] == "6px"


def test_attach_blender_glb_to_site_manifest_and_header_validation(tmp_path: Path) -> None:
    site_manifest = {
        "schema_version": "1.0",
        "project_name": "Orbital Lab",
        "design_preset": "spatial-3d-dark",
        "smooth_scroll": True,
        "motion_engine": "gsap",
        "hero_3d": {
            "enabled": False,
            "engine": "none",
            "scene": "placeholder",
            "reduced_motion_fallback": "static-poster",
        },
        "sections": [
            {
                "id": "hero",
                "archetype": "hero",
                "headline": "Realtime Spatial Core",
            }
        ],
    }
    manifest_file = tmp_path / "site.manifest.json"
    manifest_file.write_text(json.dumps(site_manifest, indent=2), encoding="utf-8")

    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    glb_file = assets_dir / "orbital-drone.glb"
    glb_file.write_bytes(_make_minimal_glb_bytes())

    res = attach_blender_glb(
        manifest_file,
        glb_file,
        scene_name="orbital-drone-rig",
        root=tmp_path,
    )
    assert res["ok"] is True
    assert res["manifest_kind"] == "site"
    assert res["glb_verified"] is True
    assert res["model_url"] == "assets/orbital-drone.glb"

    updated = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert updated["hero_3d"]["enabled"] is True
    assert updated["hero_3d"]["engine"] == "r3f"
    assert updated["hero_3d"]["model_url"] == "assets/orbital-drone.glb"
    assert updated["hero_3d"]["scene"] == "orbital-drone-rig"

    val = validate_site_manifest(updated)
    assert val["ok"] is True, val["errors"]

    # Invalid GLB header must fail and not alter manifest
    bad_glb = assets_dir / "corrupt.glb"
    bad_glb.write_bytes(b"NOTGLB123456")
    with pytest.raises(ValueError, match="Invalid GLB binary header"):
        attach_blender_glb(manifest_file, bad_glb, root=tmp_path)

    empty_glb = assets_dir / "empty.glb"
    empty_glb.write_bytes(b"glT")
    with pytest.raises(ValueError, match="Invalid GLB binary header"):
        attach_blender_glb(manifest_file, empty_glb, root=tmp_path)

    # Confirm manifest stayed untouched after invalid header error
    still_valid = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert still_valid["hero_3d"]["model_url"] == "assets/orbital-drone.glb"


def test_attach_blender_glb_to_video_manifest_and_escape_rejection(tmp_path: Path) -> None:
    video_manifest = {
        "schema_version": "2.1",
        "title": "Product Launch",
        "engine": "hyperframes",
        "resolution": "1920x1080",
        "fps": 30,
        "theme": {
            "bg": "#090d16",
            "fg": "#f8fafc",
            "accent": "#38bdf8",
            "font": "Inter",
        },
        "scenes": [
            {
                "id": "intro",
                "archetype": "title-card",
                "duration_sec": 3.0,
                "headline": "Launch",
            },
            {
                "id": "showcase",
                "archetype": "ui-showcase",
                "duration_sec": 4.0,
                "headline": "3D Showcase",
            },
        ],
    }
    manifest_file = tmp_path / "video.manifest.json"
    manifest_file.write_text(json.dumps(video_manifest, indent=2), encoding="utf-8")

    glb_file = tmp_path / "models" / "chassis.glb"
    glb_file.parent.mkdir()
    glb_file.write_bytes(_make_minimal_glb_bytes())

    # Attach to matching scene_name
    res_named = attach_blender_glb(
        manifest_file,
        glb_file,
        scene_name="showcase",
        root=tmp_path,
    )
    assert res_named["ok"] is True
    assert res_named["manifest_kind"] == "video"
    assert res_named["scene"] == "showcase"

    updated = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert "glb_asset" not in updated["scenes"][0]
    assert updated["scenes"][1]["glb_asset"] == "models/chassis.glb"

    val = validate_video_manifest(updated)
    assert val["ok"] is True, val["errors"]

    # Attach without scene_name picks first scene and supports non-existent planned path
    res_first = attach_blender_glb(
        manifest_file,
        "models/planned-intro.glb",
        root=tmp_path,
    )
    assert res_first["ok"] is True
    assert res_first["glb_verified"] is False
    updated_2 = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert updated_2["scenes"][0]["glb_asset"] == "models/planned-intro.glb"

    with pytest.raises(ValueError, match="not found"):
        attach_blender_glb(manifest_file, glb_file, scene_name="missing-scene", root=tmp_path)

    # Path escape checks for both manifest_path and glb_path
    outside_glb = tmp_path.parent / "outside_model.glb"
    outside_glb.write_bytes(_make_minimal_glb_bytes())
    try:
        with pytest.raises(ValueError, match="outside workspace root"):
            attach_blender_glb(manifest_file, "../outside_model.glb", root=tmp_path)
        with pytest.raises(ValueError, match="outside workspace root"):
            attach_blender_glb("../outside_manifest.json", glb_file, root=tmp_path)
    finally:
        outside_glb.unlink(missing_ok=True)


def test_generate_blender_export_script_valid_ast_and_writes_file(tmp_path: Path) -> None:
    prompt = 'Minimalist "Orbital" ring\nwith brushed titanium finish'
    res = generate_blender_export_script(
        prompt,
        "assets/orbital-ring.glb",
        script_out_path="scripts/export_orbital.py",
        root=tmp_path,
    )

    assert res["ok"] is True
    assert res["syntax_valid"] is True
    assert res["mcp_server"] == "blender-mcp"
    assert res["mcp_tool"] == "execute_blender_code"
    assert res["mcp_arguments"] == {"code": res["script"]}

    expected_glb = (tmp_path / "assets" / "orbital-ring.glb").resolve()
    expected_script = (tmp_path / "scripts" / "export_orbital.py").resolve()
    assert res["out_glb_path"] == str(expected_glb)
    assert res["script_out_path"] == str(expected_script)
    assert expected_script.is_file()

    script_text = expected_script.read_text(encoding="utf-8")
    assert script_text == res["script"]
    ast.parse(script_text)

    assert "bpy.ops.wm.read_factory_settings" in script_text
    assert "bpy.ops.export_scene.gltf" in script_text
    assert "export_format='GLB'" in script_text
    assert str(expected_glb) in script_text

    # In-memory mode without writing a script file
    mem_res = generate_blender_export_script(
        "Brutalist monolith pedestal",
        "models/monolith.glb",
        root=tmp_path,
    )
    assert mem_res["ok"] is True
    assert "script_out_path" not in mem_res
    ast.parse(mem_res["script"])


def test_generate_blender_export_script_rejects_escapes_and_bad_inputs(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    with pytest.raises(ValueError, match="outside workspace root"):
        generate_blender_export_script("Hero cube", "../outside/evil.glb", root=workspace)

    with pytest.raises(ValueError, match="outside workspace root"):
        generate_blender_export_script(
            "Hero cube",
            "assets/hero.glb",
            script_out_path="../outside/evil.py",
            root=workspace,
        )

    outside_script = outside / "target.py"
    outside_script.write_text("# untouched\n", encoding="utf-8")
    sym_script = workspace / "link_script.py"
    sym_script.symlink_to(outside_script)
    with pytest.raises(ValueError, match="outside workspace root"):
        generate_blender_export_script(
            "Hero cube",
            "assets/hero.glb",
            script_out_path=sym_script,
            root=workspace,
        )

    with pytest.raises(ValueError, match="scene_prompt"):
        generate_blender_export_script("   ", "assets/hero.glb", root=workspace)


def test_sync_figma_mcp_variables_unwraps_envelopes_and_writes_preset(tmp_path: Path) -> None:
    figma_payload = {
        "variableCollections": [
            {
                "id": "col-dark",
                "name": "Studio Dark",
                "defaultModeId": "dark",
                "modes": [{"modeId": "dark", "name": "Dark"}],
            }
        ],
        "variables": [
            {
                "id": "v-bg",
                "variableCollectionId": "col-dark",
                "name": "color/bg",
                "resolvedType": "COLOR",
                "valuesByMode": {"dark": {"r": 0.035, "g": 0.05, "b": 0.086, "a": 1}},
            },
            {
                "id": "v-surface",
                "variableCollectionId": "col-dark",
                "name": "color/surface",
                "resolvedType": "COLOR",
                "valuesByMode": {"dark": {"r": 0.08, "g": 0.11, "b": 0.16, "a": 1}},
            },
            {
                "id": "v-fg",
                "variableCollectionId": "col-dark",
                "name": "color/fg",
                "resolvedType": "COLOR",
                "valuesByMode": {"dark": {"r": 0.95, "g": 0.97, "b": 1.0, "a": 1}},
            },
            {
                "id": "v-accent",
                "variableCollectionId": "col-dark",
                "name": "color/accent",
                "resolvedType": "COLOR",
                "valuesByMode": {"dark": {"type": "VARIABLE_ALIAS", "id": "v-cyan"}},
            },
            {
                "id": "v-cyan",
                "variableCollectionId": "col-dark",
                "name": "palette/cyan",
                "resolvedType": "COLOR",
                "valuesByMode": {"dark": {"r": 0.22, "g": 0.74, "b": 0.97, "a": 1}},
            },
            {
                "id": "v-font",
                "variableCollectionId": "col-dark",
                "name": "fontFamily/display",
                "resolvedType": "STRING",
                "valuesByMode": {"dark": "Space Grotesk"},
            },
            {
                "id": "v-radius",
                "variableCollectionId": "col-dark",
                "name": "radius/md",
                "resolvedType": "FLOAT",
                "valuesByMode": {"dark": 12},
            },
        ],
    }

    # 1. Standard talk-to-figma-mcp content envelope
    mcp_envelope = {
        "content": [
            {"type": "text", "text": json.dumps(figma_payload)},
        ]
    }
    res = sync_figma_mcp_variables(
        mcp_envelope,
        name="mcp-studio-dark",
        out_dir="presets",
        root=tmp_path,
    )
    assert res["ok"] is True
    assert res["theme"] == "dark"
    assert res["unwrapped_envelope"] is True
    assert res["mcp_bridge"] == "talk-to-figma-mcp"
    for req_key in REQUIRED_PRESET_TOKENS:
        assert req_key in res["tokens"] and str(res["tokens"][req_key]).strip()
    assert res["tokens"]["--accent"] == "#38bdf7"
    assert res["tokens"]["--radius"] == "12px"
    assert "Space Grotesk" in res["tokens"]["--font-display"]
    out_file = Path(res["out_path"])
    assert out_file == (tmp_path / "presets" / "mcp-studio-dark.json").resolve()
    assert out_file.is_file()

    # 2. JSON-RPC wrapper with markdown-fenced JSON text content
    rpc_envelope = {
        "jsonrpc": "2.0",
        "id": 7,
        "result": {
            "content": [
                {"type": "text", "text": "Local Figma variables:\n```json\n" + json.dumps(figma_payload) + "\n```"}
            ]
        },
    }
    res_rpc = sync_figma_mcp_variables(rpc_envelope, name="rpc-theme", root=tmp_path)
    assert res_rpc["ok"] is True
    assert res_rpc["tokens"]["--accent"] == "#38bdf7"

    # 3. Direct {"variables": ...} payload without content envelope
    res_direct = sync_figma_mcp_variables({"variables": figma_payload["variables"]}, name="direct-vars", root=tmp_path)
    assert res_direct["ok"] is True
    assert res_direct["unwrapped_envelope"] is False
    assert res_direct["tokens"]["--radius"] == "12px"

    # 4. Error envelopes and path escape rejection
    with pytest.raises(ValueError, match="MCP tool returned an error"):
        sync_figma_mcp_variables(
            {"isError": True, "content": [{"type": "text", "text": "Figma plugin disconnected"}]},
            root=tmp_path,
        )

    with pytest.raises(ValueError, match="did not contain valid JSON"):
        sync_figma_mcp_variables(
            {"content": [{"type": "text", "text": "plain status message only"}]},
            root=tmp_path,
        )

    with pytest.raises(ValueError, match="outside workspace root"):
        sync_figma_mcp_variables(mcp_envelope, name="bad", out_dir="../escape", root=tmp_path)

    with pytest.raises(ValueError, match="outside workspace root"):
        sync_figma_mcp_variables("../outside-mcp.json", name="bad", root=tmp_path)
