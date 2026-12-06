"""Bounded multimodal Vision Critic Loop and deterministic PNG/HTML artifact inspection."""

from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
import re
import struct
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

try:
    from brickai.core.paths import resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import resolve_within_root

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_CRITIC_ITERATIONS = 3
MIN_PNG_DIMENSION = 100
SUPPORTED_STUDIOS = ("web", "deck", "video")

_STUDIO_RUBRICS: dict[str, dict[str, Any]] = {
    "web": {
        "studio": "web",
        "role": "design_critic",
        "reference": "agents/design-critic.md",
        "default_viewports": [[1440, 900], [390, 844]],
        "approval_threshold": 0.8,
        "criteria": [
            {
                "id": "visual_hierarchy_and_layout",
                "name": "Visual Hierarchy & Layout Alternation",
                "check": (
                    "Clear primary focal point, balanced whitespace, varied section rhythm, "
                    "and zero overlapping or clipped elements."
                ),
                "weight": 0.25,
            },
            {
                "id": "typography_and_viewport_fit",
                "name": "Typography & Viewport Fit",
                "check": (
                    "Fluid clamp() scale, readable line lengths, and zero horizontal overflow "
                    "across desktop (1440x900) and mobile (390x844)."
                ),
                "weight": 0.25,
            },
            {
                "id": "color_contrast_and_hairline_craft",
                "name": "Color Contrast & Anti-AI-Slop Craft",
                "check": (
                    "WCAG >=4.5:1 body contrast, 1px hairline borders, restrained single-accent "
                    "palette, tabular-nums, and zero glowing orbs, blur-card bloat, or pill-card bloat."
                ),
                "weight": 0.30,
            },
            {
                "id": "reduced_motion_and_media_integrity",
                "name": "Reduced Motion & Media Integrity",
                "check": (
                    "Valid non-empty renders, intact imagery, and clean prefers-reduced-motion "
                    "static fallbacks."
                ),
                "weight": 0.20,
            },
        ],
    },
    "deck": {
        "studio": "deck",
        "role": "design_critic",
        "reference": "agents/design-critic.md",
        "default_viewports": [[1280, 720]],
        "approval_threshold": 0.8,
        "criteria": [
            {
                "id": "slide_whitespace_and_anti_word_soup",
                "name": "Slide Whitespace & Anti-Word-Soup",
                "check": (
                    "Preserve >=40% open whitespace on 1280x720 slides and <=50 words per "
                    "content slide without wall-of-text density."
                ),
                "weight": 0.30,
            },
            {
                "id": "layout_alternation",
                "name": "Mandatory Layout Alternation",
                "check": (
                    "Vary visual pacing across consecutive slides (split-40-60, bento-grid, "
                    "big-metric-callout, comparison-matrix)."
                ),
                "weight": 0.25,
            },
            {
                "id": "typography_and_1280x720_bounds",
                "name": "1280x720 Safe Bounds & Typography",
                "check": (
                    "Zero DOM or text clipping/overflow inside the 1280x720 slide canvas; "
                    "clear headline hierarchy."
                ),
                "weight": 0.25,
            },
            {
                "id": "contrast_and_anti_ai_slop",
                "name": "Contrast & Anti-AI-Slop Discipline",
                "check": (
                    "WCAG contrast compliance, restrained single-accent palette, 1px hairline "
                    "structure, and zero glowing orb or pill-card clutter."
                ),
                "weight": 0.20,
            },
        ],
    },
    "video": {
        "studio": "video",
        "role": "video_director",
        "reference": "agents/video-director.md",
        "default_viewports": [[1920, 1080], [1080, 1920], [1280, 720]],
        "approval_threshold": 0.8,
        "criteria": [
            {
                "id": "framing_and_safe_zones",
                "name": "16:9 / 9:16 Framing & Safe Zones",
                "check": (
                    "Clean landscape (1920x1080 / 1280x720) or portrait (1080x1920) framing "
                    "with generous margin clearance and zero edge clipping."
                ),
                "weight": 0.30,
            },
            {
                "id": "caption_readability_and_density",
                "name": "Caption Readability & Density",
                "check": (
                    "<=25 words per scene, legible display/caption contrast over theme.bg, "
                    "and clean prefers-reduced-motion static frames."
                ),
                "weight": 0.25,
            },
            {
                "id": "pacing_and_scene_archetype_variety",
                "name": "Pacing & Visual Archetype Alternation",
                "check": (
                    "Balanced scene durations (0.5s-60s) and varied visual archetypes "
                    "(title-card, kinetic-type, ui-showcase, diagram-flow, metric-reveal)."
                ),
                "weight": 0.25,
            },
            {
                "id": "visual_craft_and_anti_ai_slop",
                "name": "Visual Craft & Anti-AI-Slop",
                "check": (
                    "Intentional surface hierarchy, restrained accent tokens, and zero generic "
                    "orb/glassmorphism clutter or render artifacts."
                ),
                "weight": 0.20,
            },
        ],
    },
}


def inspect_png_header(path: Path | str) -> dict[str, int] | None:
    """Read PNG signature and IHDR chunk (first 24 bytes) via stdlib struct."""
    target = Path(path)
    if not target.is_file():
        return None
    try:
        size = target.stat().st_size
        if size < 24:
            return None
        with target.open("rb") as fh:
            header = fh.read(24)
    except OSError:
        return None
    if len(header) < 24:
        return None
    sig, chunk_len, chunk_type, width, height = struct.unpack(">8sI4sII", header)
    if sig != PNG_SIGNATURE or chunk_len != 13 or chunk_type != b"IHDR":
        return None
    if width <= 0 or height <= 0:
        return None
    return {
        "width": int(width),
        "height": int(height),
        "bytes": int(size),
    }


def _validate_max_iterations(max_iterations: int) -> int:
    if (
        isinstance(max_iterations, bool)
        or not isinstance(max_iterations, int)
        or max_iterations < 1
        or max_iterations > MAX_CRITIC_ITERATIONS
    ):
        raise ValueError(
            f"max_iterations must be an integer between 1 and {MAX_CRITIC_ITERATIONS}."
        )
    return max_iterations


def _normalize_studio(studio: str) -> str:
    norm = str(studio).strip().lower()
    if norm not in _STUDIO_RUBRICS:
        raise ValueError(
            f"Unsupported studio {studio!r}; expected one of {', '.join(SUPPORTED_STUDIOS)}."
        )
    return norm


def _normalize_expected_viewports(
    expected_viewports: list[tuple[int, int]] | None,
) -> list[tuple[int, int]] | None:
    if expected_viewports is None:
        return None
    normalized: list[tuple[int, int]] = []
    for item in expected_viewports:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise ValueError(f"Invalid viewport tuple {item!r}; expected (width, height).")
        w, h = item
        if (
            isinstance(w, bool)
            or isinstance(h, bool)
            or not isinstance(w, int)
            or not isinstance(h, int)
            or w <= 0
            or h <= 0
        ):
            raise ValueError(f"Viewport dimensions must be positive integers: {item!r}.")
        normalized.append((int(w), int(h)))
    return normalized


def _build_rubric(studio: str) -> dict[str, Any]:
    return copy.deepcopy(_STUDIO_RUBRICS[studio])


def _resolve_artifact_paths(
    artifact_paths: list[str | Path] | str | Path,
    root: str | Path | None,
) -> list[Path]:
    raw_items: list[str | Path]
    if isinstance(artifact_paths, (str, Path)):
        raw_items = [artifact_paths]
    else:
        raw_items = list(artifact_paths)
    resolved_paths: list[Path] = []
    for raw in raw_items:
        resolved, _ = resolve_within_root(raw, root)
        resolved_paths.append(resolved)
    return resolved_paths


def _load_web_auditor_helpers() -> tuple[Any, Any, Any]:
    try:
        from brickai.studios.web_auditor import (
            _AuditHTMLParser,
            _collect_local_external_css,
            detect_ai_slop,
        )
    except ModuleNotFoundError:  # direct script execution fallback
        from web_auditor import (  # type: ignore[no-redef]
            _AuditHTMLParser,
            _collect_local_external_css,
            detect_ai_slop,
        )
    return detect_ai_slop, _AuditHTMLParser, _collect_local_external_css


def _inspect_png_artifact(
    resolved: Path,
    expected_set: set[tuple[int, int]] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    defects: list[dict[str, Any]] = []
    if not resolved.is_file():
        defects.append(
            {
                "code": "MISSING_ARTIFACT",
                "severity": "error",
                "artifact": str(resolved),
                "message": f"Visual artifact does not exist: {resolved.name}.",
                "remediation": "Re-generate or capture the missing visual artifact before review.",
            }
        )
        return {
            "path": str(resolved),
            "kind": "png",
            "exists": False,
            "bytes": 0,
            "width": None,
            "height": None,
            "valid_png": False,
        }, defects

    header = inspect_png_header(resolved)
    file_size = resolved.stat().st_size
    if header is None:
        defects.append(
            {
                "code": "INVALID_PNG_ARTIFACT",
                "severity": "error",
                "artifact": str(resolved),
                "message": (
                    f"PNG artifact '{resolved.name}' ({file_size} bytes) is empty or has "
                    "an invalid PNG IHDR header."
                ),
                "remediation": "Re-capture a valid non-empty PNG screenshot.",
            }
        )
        return {
            "path": str(resolved),
            "kind": "png",
            "exists": True,
            "bytes": int(file_size),
            "width": None,
            "height": None,
            "valid_png": False,
        }, defects

    width = header["width"]
    height = header["height"]
    meta = {
        "path": str(resolved),
        "kind": "png",
        "exists": True,
        "bytes": header["bytes"],
        "width": width,
        "height": height,
        "valid_png": True,
    }
    if width < MIN_PNG_DIMENSION or height < MIN_PNG_DIMENSION:
        defects.append(
            {
                "code": "TINY_PNG_ARTIFACT",
                "severity": "error",
                "artifact": str(resolved),
                "message": (
                    f"PNG artifact '{resolved.name}' dimensions {width}x{height} are below "
                    f"minimum {MIN_PNG_DIMENSION}x{MIN_PNG_DIMENSION}."
                ),
                "remediation": "Render the target at full desktop/mobile/slide viewport resolution.",
            }
        )
    if expected_set is not None and (width, height) not in expected_set:
        expected_label = ", ".join(f"{w}x{h}" for w, h in sorted(expected_set))
        defects.append(
            {
                "code": "VIEWPORT_MISMATCH",
                "severity": "error",
                "artifact": str(resolved),
                "message": (
                    f"PNG artifact '{resolved.name}' dimensions {width}x{height} do not match "
                    f"expected viewports ({expected_label})."
                ),
                "remediation": f"Capture screenshots matching expected viewport(s): {expected_label}.",
            }
        )
    return meta, defects


def _inspect_html_or_css_artifact(
    resolved: Path,
    *,
    is_css: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    kind = "css" if is_css else "html"
    if not resolved.is_file():
        return {
            "path": str(resolved),
            "kind": kind,
            "exists": False,
            "bytes": 0,
            "ai_slop_count": 0,
        }, [
            {
                "code": "MISSING_ARTIFACT",
                "severity": "error",
                "artifact": str(resolved),
                "message": f"Visual artifact does not exist: {resolved.name}.",
                "remediation": "Ensure the built HTML/CSS artifact exists before critique.",
            }
        ]

    text = resolved.read_text(encoding="utf-8", errors="replace")
    file_size = resolved.stat().st_size
    if not text.strip():
        return {
            "path": str(resolved),
            "kind": kind,
            "exists": True,
            "bytes": int(file_size),
            "ai_slop_count": 0,
        }, [
            {
                "code": "EMPTY_HTML_ARTIFACT" if not is_css else "EMPTY_VISUAL_ARTIFACT",
                "severity": "error",
                "artifact": str(resolved),
                "message": f"{kind.upper()} artifact '{resolved.name}' is empty.",
                "remediation": "Rebuild the rendered output before running the vision critic.",
            }
        ]

    detect_ai_slop, parser_cls, collect_external_css = _load_web_auditor_helpers()
    if is_css:
        raw_defects = detect_ai_slop("", text, strict_design=True)
    else:
        parser = parser_cls()
        parser.feed(text)
        external_css = collect_external_css(resolved, parser.stylesheet_hrefs)
        raw_defects = detect_ai_slop(text, "\n".join(external_css), strict_design=True)

    slop_defects = [dict(item, artifact=str(resolved)) for item in raw_defects]
    return {
        "path": str(resolved),
        "kind": kind,
        "exists": True,
        "bytes": int(file_size),
        "ai_slop_count": len(slop_defects),
    }, slop_defects


def _inspect_all_artifacts(
    resolved_paths: list[Path],
    expected_viewports: list[tuple[int, int]] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not resolved_paths:
        return [], [
            {
                "code": "NO_VISUAL_ARTIFACTS",
                "severity": "error",
                "artifact": "",
                "message": "No visual artifacts were provided for inspection.",
                "remediation": "Capture PNG screenshots or pass local HTML artifacts to critique.",
            }
        ]

    expected_set = set(expected_viewports) if expected_viewports is not None else None
    artifacts: list[dict[str, Any]] = []
    defects: list[dict[str, Any]] = []

    for resolved in resolved_paths:
        suffix = resolved.suffix.lower()
        if suffix == ".png":
            meta, item_defects = _inspect_png_artifact(resolved, expected_set)
        elif suffix in (".html", ".htm"):
            meta, item_defects = _inspect_html_or_css_artifact(resolved, is_css=False)
        elif suffix == ".css":
            meta, item_defects = _inspect_html_or_css_artifact(resolved, is_css=True)
        else:
            exists = resolved.is_file()
            file_size = resolved.stat().st_size if exists else 0
            kind = suffix.lstrip(".") or "file"
            meta = {
                "path": str(resolved),
                "kind": kind,
                "exists": exists,
                "bytes": int(file_size),
            }
            item_defects = []
            if not exists:
                item_defects.append(
                    {
                        "code": "MISSING_ARTIFACT",
                        "severity": "error",
                        "artifact": str(resolved),
                        "message": f"Visual artifact does not exist: {resolved.name}.",
                        "remediation": "Ensure the artifact file exists within workspace root.",
                    }
                )
            elif file_size == 0:
                item_defects.append(
                    {
                        "code": "EMPTY_VISUAL_ARTIFACT",
                        "severity": "error",
                        "artifact": str(resolved),
                        "message": f"Visual artifact '{resolved.name}' is 0 bytes.",
                        "remediation": "Re-generate a non-empty artifact file.",
                    }
                )
        artifacts.append(meta)
        defects.extend(item_defects)

    return artifacts, defects


def _build_packet(
    *,
    studio: str,
    iteration: int,
    max_iterations: int,
    rubric: dict[str, Any],
    expected_viewports: list[tuple[int, int]] | None,
    artifacts: list[dict[str, Any]],
    deterministic_defects: list[dict[str, Any]],
    prior_defects: list[dict[str, Any]],
) -> dict[str, Any]:
    has_det_errors = any(d.get("severity", "error") == "error" for d in deterministic_defects)
    return {
        "studio": studio,
        "iteration": iteration,
        "max_iterations": max_iterations,
        "rubric": rubric,
        "expected_viewports": (
            [[w, h] for w, h in expected_viewports]
            if expected_viewports is not None
            else None
        ),
        "artifacts": artifacts,
        "deterministic_defects": deterministic_defects,
        "deterministic_ok": not has_det_errors,
        "prior_defects": list(prior_defects),
        "target_model_role": "vision_critic",
        "instructions": (
            f"Evaluate the {studio} visual artifacts against the provided rubric. "
            "Return JSON with keys: approved (bool), score (float 0.0-1.0), "
            "defects (list of structured defect dicts), and manifest_patches (list of patch dicts)."
        ),
    }


def _normalize_critic_verdict(
    verdict: Any,
    deterministic_defects: list[dict[str, Any]],
) -> tuple[bool, float | None, list[dict[str, Any]], list[Any]]:
    if not isinstance(verdict, dict):
        raise ValueError("critic_fn must return a dict.")

    approved = (
        bool(verdict.get("approved"))
        if "approved" in verdict
        else bool(verdict.get("ok", False))
    )

    raw_score = verdict.get("score")
    if (
        raw_score is not None
        and not isinstance(raw_score, bool)
        and isinstance(raw_score, (int, float))
    ):
        score: float | None = float(raw_score)
    else:
        score = None

    raw_defects = verdict.get("defects")
    defects: list[dict[str, Any]] = []
    if isinstance(raw_defects, (list, tuple)):
        for item in raw_defects:
            if isinstance(item, dict):
                defects.append(dict(item))
            else:
                defects.append(
                    {
                        "code": "VISION_CRITIC_DEFECT",
                        "severity": "error",
                        "message": str(item),
                    }
                )
    elif not approved:
        defects = list(deterministic_defects) or [
            {
                "code": "VISION_CRITIC_REJECTED",
                "severity": "error",
                "message": "Multimodal critic rejected visual artifacts without approval.",
            }
        ]

    raw_patches = verdict.get("manifest_patches")
    manifest_patches = list(raw_patches) if isinstance(raw_patches, (list, tuple)) else []
    return approved, score, defects, manifest_patches


def critique_visual_artifacts(
    artifact_paths: list[str | Path],
    *,
    studio: str = "web",
    expected_viewports: list[tuple[int, int]] | None = None,
    critic_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    max_iterations: int = MAX_CRITIC_ITERATIONS,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Run deterministic local artifact checks and an optional bounded multimodal critic loop."""
    studio_norm = _normalize_studio(studio)
    validated_max = _validate_max_iterations(max_iterations)
    normalized_viewports = _normalize_expected_viewports(expected_viewports)
    if critic_fn is not None and not callable(critic_fn):
        raise TypeError("critic_fn must be callable when provided.")

    resolved_paths = _resolve_artifact_paths(artifact_paths, root)
    rubric = _build_rubric(studio_norm)

    if critic_fn is None:
        artifacts, defects = _inspect_all_artifacts(resolved_paths, normalized_viewports)
        packet = _build_packet(
            studio=studio_norm,
            iteration=1,
            max_iterations=validated_max,
            rubric=rubric,
            expected_viewports=normalized_viewports,
            artifacts=artifacts,
            deterministic_defects=defects,
            prior_defects=[],
        )
        has_errors = any(d.get("severity", "error") == "error" for d in defects)
        return {
            "ok": not has_errors,
            "mode": "deterministic_rubric",
            "studio": studio_norm,
            "iterations": 1,
            "max_iterations": validated_max,
            "defects": defects,
            "packet": packet,
            "artifacts": artifacts,
        }

    prior_defects: list[dict[str, Any]] = []
    iterations_run = 0
    approved = False
    score: float | None = None
    final_defects: list[dict[str, Any]] = []
    manifest_patches: list[Any] = []
    artifacts: list[dict[str, Any]] = []

    for iteration in range(1, validated_max + 1):
        iterations_run = iteration
        artifacts, det_defects = _inspect_all_artifacts(resolved_paths, normalized_viewports)
        packet = _build_packet(
            studio=studio_norm,
            iteration=iteration,
            max_iterations=validated_max,
            rubric=rubric,
            expected_viewports=normalized_viewports,
            artifacts=artifacts,
            deterministic_defects=det_defects,
            prior_defects=prior_defects,
        )
        verdict = critic_fn(packet)
        approved, score, final_defects, manifest_patches = _normalize_critic_verdict(
            verdict, det_defects
        )
        prior_defects = list(final_defects)
        if approved:
            break

    return {
        "ok": approved,
        "mode": "multimodal_critic",
        "studio": studio_norm,
        "iterations": iterations_run,
        "max_iterations": validated_max,
        "score": score,
        "defects": final_defects,
        "manifest_patches": manifest_patches,
        "artifacts": artifacts,
    }


_VLM_SYSTEM_PROMPT = (
    "You are a strict multimodal visual design critic. Evaluate the attached visual "
    "artifacts against the provided studio rubric. Respond ONLY with a valid JSON object "
    "containing keys: approved (bool), score (float 0.0-1.0), defects (list of objects "
    "with code, severity, message, remediation), and manifest_patches (list of patch objects)."
)
_CODE_FENCE_RE = re.compile(r"^\s*```(?:[a-zA-Z0-9_-]+)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def _validate_vlm_config(model: str, base_url: str, timeout: int | float) -> str:
    if not isinstance(model, str) or not model.strip():
        raise ValueError("model must be a non-empty string.")
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty http(s) URL.")
    parsed = urllib.parse.urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"base_url must be an http(s) URL; got {base_url!r}.")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout must be a positive number.")
    return base_url.strip().rstrip("/")


def _encode_packet_pngs(packet: dict[str, Any]) -> list[str]:
    """Read and base64-encode existing .png artifacts referenced in ``packet['artifacts']``."""
    encoded: list[str] = []
    for item in packet.get("artifacts") or []:
        if not isinstance(item, dict):
            continue
        if item.get("exists") is False:
            continue
        raw_path = item.get("path")
        if not isinstance(raw_path, (str, Path)):
            continue
        target = Path(raw_path)
        if item.get("kind") != "png" and target.suffix.lower() != ".png":
            continue
        try:
            if not target.is_file():
                continue
            raw_bytes = target.read_bytes()
        except OSError:
            continue
        if raw_bytes:
            encoded.append(base64.b64encode(raw_bytes).decode("ascii"))
    return encoded


def _build_vlm_prompt(packet: dict[str, Any]) -> str:
    """Serialize studio rubric, artifact metadata, and prior defects into a VLM prompt."""
    payload = {
        "studio": packet.get("studio"),
        "iteration": packet.get("iteration"),
        "max_iterations": packet.get("max_iterations"),
        "expected_viewports": packet.get("expected_viewports"),
        "rubric": packet.get("rubric"),
        "artifacts": packet.get("artifacts"),
        "deterministic_ok": packet.get("deterministic_ok"),
        "deterministic_defects": packet.get("deterministic_defects"),
        "prior_defects": packet.get("prior_defects"),
        "instructions": packet.get("instructions"),
    }
    return (
        "Evaluate the attached visual artifacts using this studio critique packet:\n\n"
        f"{json.dumps(payload, indent=2)}\n\n"
        "Return ONLY a JSON object with keys: approved, score, defects, manifest_patches."
    )


def _error_verdict(code: str, message: str, remediation: str) -> dict[str, Any]:
    return {
        "approved": False,
        "score": 0.0,
        "defects": [
            {
                "code": code,
                "severity": "error",
                "message": message,
                "remediation": remediation,
            }
        ],
        "manifest_patches": [],
    }


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("Empty response content from vision critic model.")
    cleaned = raw_text.strip()
    fence_match = _CODE_FENCE_RE.match(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(cleaned[start : end + 1])

    if not isinstance(parsed, dict):
        raise ValueError("Vision critic model output must decode to a JSON object.")
    return parsed


def _parse_vlm_verdict_text(
    raw_text: str,
    deterministic_defects: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        parsed = _extract_json_object(raw_text)
        approved, score, defects, manifest_patches = _normalize_critic_verdict(
            parsed, deterministic_defects
        )
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        return _error_verdict(
            "VISION_CRITIC_PARSE_ERROR",
            f"Failed to parse vision critic JSON verdict: {exc}",
            "Ensure the VLM returns valid JSON with keys: approved, score, defects, manifest_patches.",
        )
    return {
        "approved": approved,
        "score": score,
        "defects": defects,
        "manifest_patches": manifest_patches,
    }


def _post_vlm_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int | float,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if isinstance(status, int) and status >= 400:
                return None, _error_verdict(
                    "VISION_CRITIC_HTTP_ERROR",
                    f"Vision critic endpoint {url} returned HTTP {status}.",
                    "Check VLM endpoint health, model availability, and credentials.",
                )
            raw_resp = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw_resp)
    except urllib.error.HTTPError as exc:
        return None, _error_verdict(
            "VISION_CRITIC_HTTP_ERROR",
            f"Vision critic endpoint {url} returned HTTP {exc.code}: {exc.reason}",
            "Check VLM endpoint health, model availability, and credentials.",
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, _error_verdict(
            "VISION_CRITIC_NETWORK_ERROR",
            f"Vision critic request to {url} failed: {exc}",
            "Verify that the VLM service is reachable and retry within timeout.",
        )
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        return None, _error_verdict(
            "VISION_CRITIC_JSON_ERROR",
            f"Vision critic endpoint {url} returned invalid JSON: {exc}",
            "Verify the endpoint speaks Ollama /api/chat or OpenAI /chat/completions JSON.",
        )

    if not isinstance(data, dict):
        return None, _error_verdict(
            "VISION_CRITIC_JSON_ERROR",
            f"Vision critic endpoint {url} returned non-object JSON payload.",
            "Verify the endpoint response schema.",
        )
    return data, None


def make_ollama_vision_critic(
    model: str = "llama3.2-vision",
    base_url: str = "http://127.0.0.1:11434",
    timeout: int = 30,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build a ``critic_fn(packet)`` adapter backed by Ollama's ``/api/chat`` endpoint."""
    clean_base = _validate_vlm_config(model, base_url, timeout)
    endpoint = f"{clean_base}/api/chat"
    clean_model = model.strip()

    def _critic(packet: dict[str, Any]) -> dict[str, Any]:
        images_b64 = _encode_packet_pngs(packet)
        prompt = _build_vlm_prompt(packet)
        det_defects = [
            d for d in (packet.get("deterministic_defects") or []) if isinstance(d, dict)
        ]

        user_msg: dict[str, Any] = {"role": "user", "content": prompt}
        if images_b64:
            user_msg["images"] = images_b64

        payload: dict[str, Any] = {
            "model": clean_model,
            "messages": [
                {"role": "system", "content": _VLM_SYSTEM_PROMPT},
                user_msg,
            ],
            "stream": False,
            "format": "json",
        }
        data, err_verdict = _post_vlm_json(
            endpoint,
            payload,
            {"Content-Type": "application/json"},
            timeout,
        )
        if err_verdict is not None or data is None:
            assert err_verdict is not None
            return err_verdict

        if "approved" in data and "message" not in data and "response" not in data:
            approved, score, defects, patches = _normalize_critic_verdict(data, det_defects)
            return {
                "approved": approved,
                "score": score,
                "defects": defects,
                "manifest_patches": patches,
            }

        raw_content: Any = None
        msg = data.get("message")
        if isinstance(msg, dict):
            raw_content = msg.get("content")
        if raw_content is None and "response" in data:
            raw_content = data.get("response")
        if not isinstance(raw_content, str):
            return _error_verdict(
                "VISION_CRITIC_PARSE_ERROR",
                "Ollama response missing string 'message.content'.",
                "Ensure Ollama /api/chat returns a standard message object.",
            )
        return _parse_vlm_verdict_text(raw_content, det_defects)

    return _critic


def make_openai_vision_critic(
    model: str = "gpt-4o-mini",
    api_key: str | None = None,
    base_url: str = "https://api.openai.com/v1",
    timeout: int = 30,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build a ``critic_fn(packet)`` adapter backed by an OpenAI-compatible ``/chat/completions`` endpoint."""
    clean_base = _validate_vlm_config(model, base_url, timeout)
    endpoint = f"{clean_base}/chat/completions"
    clean_model = model.strip()

    def _critic(packet: dict[str, Any]) -> dict[str, Any]:
        images_b64 = _encode_packet_pngs(packet)
        prompt = _build_vlm_prompt(packet)
        det_defects = [
            d for d in (packet.get("deterministic_defects") or []) if isinstance(d, dict)
        ]

        content_parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for b64_img in images_b64:
            content_parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64_img}"},
                }
            )

        payload: dict[str, Any] = {
            "model": clean_model,
            "messages": [
                {"role": "system", "content": _VLM_SYSTEM_PROMPT},
                {"role": "user", "content": content_parts},
            ],
            "temperature": 0.0,
        }
        resolved_key = (
            api_key.strip()
            if api_key is not None
            else os.environ.get("OPENAI_API_KEY", "").strip()
        )
        headers = {"Content-Type": "application/json"}
        if resolved_key:
            headers["Authorization"] = f"Bearer {resolved_key}"

        data, err_verdict = _post_vlm_json(endpoint, payload, headers, timeout)
        if err_verdict is not None or data is None:
            assert err_verdict is not None
            return err_verdict

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return _error_verdict(
                "VISION_CRITIC_PARSE_ERROR",
                "OpenAI-compatible response missing non-empty 'choices' array.",
                "Verify the endpoint returned a valid /chat/completions JSON response.",
            )
        message = choices[0].get("message")
        raw_content = message.get("content") if isinstance(message, dict) else None
        if isinstance(raw_content, list):
            raw_content = "".join(
                part.get("text", "")
                for part in raw_content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        if not isinstance(raw_content, str):
            return _error_verdict(
                "VISION_CRITIC_PARSE_ERROR",
                "OpenAI-compatible response missing string 'choices[0].message.content'.",
                "Verify the VLM returned text JSON content in choices[0].message.content.",
            )
        return _parse_vlm_verdict_text(raw_content, det_defects)

    return _critic
