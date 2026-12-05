"""Bounded multimodal Vision Critic Loop and deterministic PNG/HTML artifact inspection."""

from __future__ import annotations

import copy
from pathlib import Path
import struct
from typing import Any, Callable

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
