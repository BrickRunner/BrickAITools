"""Figma / DTCG design token bridges and Blender GLB asset attachers."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any

try:
    from brickai.core.paths import resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import resolve_within_root  # type: ignore[import-not-found, no-redef]

GLB_MAGIC = b"glTF"

_DEFAULT_FLUID_SCALE: dict[str, str] = {
    "--text-display": "clamp(2.5rem, 5.2vw, 5rem)",
    "--text-h1": "clamp(2.125rem, 4.2vw, 3.85rem)",
    "--text-h2": "clamp(1.625rem, 2.8vw, 2.6rem)",
    "--text-h3": "clamp(1.1875rem, 1.5vw, 1.5rem)",
    "--text-body": "clamp(1rem, 0.35vw + 0.92rem, 1.125rem)",
    "--text-sm": "clamp(0.8125rem, 0.2vw + 0.78rem, 0.9rem)",
}

_GENERIC_FONT_FAMILIES = frozenset(
    {
        "sans-serif",
        "serif",
        "monospace",
        "cursive",
        "fantasy",
        "system-ui",
        "ui-sans-serif",
        "ui-serif",
        "ui-monospace",
        "-apple-system",
        "BlinkMacSystemFont",
    }
)

_HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_CSS_COLOR_RE = re.compile(r"^(?:rgb|rgba|hsl|hsla|oklch|oklab|lab|lch|color)\(", re.IGNORECASE)
_ALIAS_EXACT_RE = re.compile(r"^\{([^{}]+)\}$")
_ALIAS_INLINE_RE = re.compile(r"\{([^{}]+)\}")


def _resolve_bounded_path(
    target: str | Path,
    root: str | Path | None,
    *,
    expect_dir: bool = False,
) -> tuple[Path, Path]:
    if root is not None:
        return resolve_within_root(target, root)
    raw = Path(target)
    if raw.is_absolute():
        resolved = raw.resolve()
        base = resolved if (expect_dir or resolved.is_dir()) else resolved.parent
        return resolve_within_root(resolved, base)
    return resolve_within_root(raw, Path.cwd().resolve())


def _normalize_hex(raw_hex: str) -> str | None:
    stripped = raw_hex.strip()
    if not _HEX_COLOR_RE.fullmatch(stripped):
        return None
    digits = stripped[1:].lower()
    if len(digits) == 3:
        return "#" + "".join(ch * 2 for ch in digits)
    if len(digits) == 4:
        return "#" + "".join(ch * 2 for ch in digits[:3])
    if len(digits) == 6:
        return "#" + digits
    if len(digits) == 8:
        if digits[6:8] == "ff":
            return "#" + digits[:6]
        return "#" + digits
    return None


def _relative_luminance(hex_color: str) -> float:
    norm = _normalize_hex(hex_color)
    if not norm:
        return 0.5
    rgb = [int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16)]
    channels: list[float] = []
    for c in rgb:
        s = c / 255.0
        channels.append(s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_rgba_dict(node: Any) -> bool:
    return (
        isinstance(node, dict)
        and {"r", "g", "b"}.issubset(node.keys())
        and _is_number(node["r"])
        and _is_number(node["g"])
        and _is_number(node["b"])
    )


def _rgba_to_css(r_raw: float, g_raw: float, b_raw: float, a_raw: float | None = None) -> str:
    scale = 1.0 if max(r_raw, g_raw, b_raw) > 1.0 else 255.0
    r = max(0, min(255, int(round(float(r_raw) * scale))))
    g = max(0, min(255, int(round(float(g_raw) * scale))))
    b = max(0, min(255, int(round(float(b_raw) * scale))))
    if a_raw is not None:
        alpha = float(a_raw)
        if alpha > 1.0 and scale == 1.0:
            alpha = alpha / 255.0
        alpha = max(0.0, min(1.0, alpha))
        if alpha < 0.999:
            return f"rgba({r}, {g}, {b}, {alpha:.3g})"
    return f"#{r:02x}{g:02x}{b:02x}"


def _is_dtcg_color_dict(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    if isinstance(node.get("hex"), str) and _normalize_hex(node["hex"]) is not None:
        return True
    comps = node.get("components")
    return (
        isinstance(comps, list)
        and len(comps) >= 3
        and all(_is_number(c) for c in comps[:3])
    )


def _is_dtcg_dimension_dict(node: Any) -> bool:
    return (
        isinstance(node, dict)
        and _is_number(node.get("value"))
        and isinstance(node.get("unit"), str)
        and bool(node["unit"].strip())
    )


def _format_number(val: float) -> str:
    if float(val).is_integer():
        return str(int(val))
    return f"{val:g}"


def _format_font_family(value: Any) -> str | None:
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                continue
            fam = item.strip().strip("\"'")
            if fam in _GENERIC_FONT_FAMILIES or not any(ch in fam for ch in (" ", "\t")):
                parts.append(fam)
            else:
                parts.append(f'"{fam}"')
        return ", ".join(parts) if parts else None

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if "," in text or '"' in text or "'" in text:
            return text
        if text in _GENERIC_FONT_FAMILIES or " " not in text:
            return text
        return f'"{text}"'
    return None


def _normalize_color_value(value: Any) -> str | None:
    if _is_rgba_dict(value):
        alpha = float(value["a"]) if _is_number(value.get("a")) else None
        return _rgba_to_css(float(value["r"]), float(value["g"]), float(value["b"]), alpha)
    if _is_dtcg_color_dict(value):
        if isinstance(value.get("hex"), str):
            norm = _normalize_hex(value["hex"])
            if norm is not None:
                return norm
        comps = value["components"]
        alpha = float(value["alpha"]) if _is_number(value.get("alpha")) else None
        return _rgba_to_css(float(comps[0]), float(comps[1]), float(comps[2]), alpha)
    if isinstance(value, str):
        text = value.strip()
        norm = _normalize_hex(text)
        if norm is not None:
            return norm
        if _CSS_COLOR_RE.match(text):
            return text
    return None


def _normalize_dimension_value(value: Any) -> str | None:
    if _is_dtcg_dimension_dict(value):
        return f"{_format_number(float(value['value']))}{value['unit'].strip()}"
    if _is_number(value):
        return f"{_format_number(float(value))}px"
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", text):
            return f"{text}px"
        if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:px|rem|em|%|vw|vh)", text, re.IGNORECASE):
            return text
    return None


def _normalize_easing_value(value: Any) -> str | None:
    if isinstance(value, list) and len(value) == 4 and all(_is_number(v) for v in value):
        nums = ", ".join(_format_number(float(v)) for v in value)
        return f"cubic-bezier({nums})"
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _pick_mode_value(
    var_obj: dict[str, Any],
    preferred_mode_id: str | None = None,
) -> Any:
    values_by_mode = var_obj.get("valuesByMode")
    if isinstance(values_by_mode, dict) and values_by_mode:
        if preferred_mode_id is not None and preferred_mode_id in values_by_mode:
            return values_by_mode[preferred_mode_id]
        first_key = next(iter(values_by_mode))
        return values_by_mode[first_key]
    if "$value" in var_obj:
        return var_obj["$value"]
    if "value" in var_obj:
        return var_obj["value"]
    return None


def _extract_figma_variables(
    raw: dict[str, Any],
) -> list[tuple[list[str], str, Any]]:
    """Extract normalized ``(path_parts, type_hint, raw_value)`` entries from Figma variable schemas."""
    entries: list[tuple[list[str], str, Any]] = []
    var_index: dict[str, tuple[dict[str, Any], str | None]] = {}
    collection_default_mode: dict[str, str] = {}

    meta = raw.get("meta")
    if isinstance(meta, dict):
        collections = meta.get("variableCollections")
        if isinstance(collections, dict):
            for col_id, col_obj in collections.items():
                if not isinstance(col_obj, dict):
                    continue
                default_mode = col_obj.get("defaultModeId")
                if not isinstance(default_mode, str) and isinstance(col_obj.get("modes"), list):
                    modes = col_obj["modes"]
                    if modes and isinstance(modes[0], dict) and isinstance(modes[0].get("modeId"), str):
                        default_mode = modes[0]["modeId"]
                if isinstance(default_mode, str):
                    collection_default_mode[str(col_id)] = default_mode
        variables = meta.get("variables")
        if isinstance(variables, dict):
            for var_id, var_obj in variables.items():
                if isinstance(var_obj, dict):
                    col_id = str(var_obj.get("variableCollectionId", ""))
                    var_index[str(var_id)] = (var_obj, collection_default_mode.get(col_id))

    top_collections = raw.get("collections")
    if isinstance(top_collections, list):
        for col in top_collections:
            if not isinstance(col, dict):
                continue
            default_mode = col.get("defaultModeId")
            if not isinstance(default_mode, str) and isinstance(col.get("modes"), list):
                modes = col["modes"]
                if modes and isinstance(modes[0], dict) and isinstance(modes[0].get("modeId"), str):
                    default_mode = modes[0]["modeId"]
            col_vars = col.get("variables")
            col_prefix = str(col.get("name", "")).strip()
            if isinstance(col_vars, list):
                for idx, var_obj in enumerate(col_vars):
                    if isinstance(var_obj, dict):
                        vid = str(var_obj.get("id") or f"{col_prefix}:{idx}:{var_obj.get('name', '')}")
                        var_index[vid] = (var_obj, default_mode if isinstance(default_mode, str) else None)
            elif isinstance(col_vars, dict):
                for vid, var_obj in col_vars.items():
                    if isinstance(var_obj, dict):
                        var_index[str(vid)] = (
                            var_obj,
                            default_mode if isinstance(default_mode, str) else None,
                        )

    top_variables = raw.get("variables")
    if isinstance(top_variables, list):
        for idx, var_obj in enumerate(top_variables):
            if isinstance(var_obj, dict):
                vid = str(var_obj.get("id") or f"var:{idx}:{var_obj.get('name', '')}")
                var_index.setdefault(vid, (var_obj, None))
    elif isinstance(top_variables, dict):
        for vid, var_obj in top_variables.items():
            if isinstance(var_obj, dict):
                var_index.setdefault(str(vid), (var_obj, None))

    def _resolve_var_value(val: Any, depth: int = 0) -> Any:
        if depth >= 8:
            return val
        if isinstance(val, dict) and val.get("type") == "VARIABLE_ALIAS" and "id" in val:
            target = var_index.get(str(val["id"]))
            if target is None:
                return val
            target_obj, target_mode = target
            return _resolve_var_value(_pick_mode_value(target_obj, target_mode), depth + 1)
        return val

    for var_obj, default_mode in var_index.values():
        var_name = var_obj.get("name")
        if not isinstance(var_name, str) or not var_name.strip():
            continue
        type_hint = str(var_obj.get("resolvedType") or var_obj.get("type") or "").strip().lower()
        resolved_val = _resolve_var_value(_pick_mode_value(var_obj, default_mode))
        if resolved_val is None:
            continue
        parts = [p for p in re.split(r"[./]+", var_name.strip()) if p]
        if parts:
            entries.append((parts, type_hint, resolved_val))

    return entries


def _is_leaf_token_dict(node: dict[str, Any]) -> bool:
    if "$value" in node:
        return True
    if _is_rgba_dict(node) or _is_dtcg_color_dict(node) or _is_dtcg_dimension_dict(node):
        return True
    if "value" in node:
        val = node["value"]
        if (
            "type" in node
            or "$type" in node
            or not isinstance(val, dict)
            or _is_rgba_dict(val)
            or _is_dtcg_color_dict(val)
            or _is_dtcg_dimension_dict(val)
        ):
            return True
    return False


def _walk_token_tree(
    node: Any,
    prefix: list[str],
    inherited_type: str,
    out: list[tuple[list[str], str, Any]],
) -> None:
    if isinstance(node, dict):
        if _is_leaf_token_dict(node):
            if "$value" in node:
                tok_type = str(node.get("$type") or node.get("type") or inherited_type).strip().lower()
                val = node["$value"]
            elif "value" in node and not _is_rgba_dict(node) and not _is_dtcg_color_dict(node) and not _is_dtcg_dimension_dict(node):
                tok_type = str(node.get("$type") or node.get("type") or inherited_type).strip().lower()
                val = node["value"]
            else:
                tok_type = inherited_type
                val = node
            if prefix:
                out.append((prefix, tok_type, val))
            return

        group_type = inherited_type
        if isinstance(node.get("$type"), str) and node["$type"].strip():
            group_type = node["$type"].strip().lower()
        elif (
            isinstance(node.get("type"), str)
            and node["type"].strip()
            and not any(k in node for k in ("bg", "surface", "fg", "accent", "body", "display"))
        ):
            group_type = node["type"].strip().lower()

        for key, child in node.items():
            if not isinstance(key, str) or not key.strip():
                continue
            if key.startswith("$"):
                continue
            if not prefix and key in {"collections", "variables", "meta"}:
                continue
            key_parts = [p for p in re.split(r"[./]+", key.strip()) if p]
            _walk_token_tree(child, [*prefix, *key_parts], group_type, out)
        return

    if prefix and (
        isinstance(node, (str, int, float))
        and not isinstance(node, bool)
        or (isinstance(node, list) and node)
    ):
        out.append((prefix, inherited_type, node))


def _resolve_dtcg_aliases(entries: list[tuple[list[str], str, Any]]) -> list[tuple[list[str], str, Any]]:
    lookup: dict[str, tuple[str, Any]] = {}
    for parts, t_hint, val in entries:
        dot_key = ".".join(parts).lower()
        lookup[dot_key] = (t_hint, val)
        if len(parts) > 1:
            lookup.setdefault(".".join(parts[1:]).lower(), (t_hint, val))

    def _resolve(val: Any, t_hint: str, depth: int = 0) -> tuple[str, Any]:
        if depth >= 8 or not isinstance(val, str):
            return t_hint, val
        stripped = val.strip()
        exact = _ALIAS_EXACT_RE.fullmatch(stripped)
        if exact:
            ref = exact.group(1).strip().replace("/", ".").lower()
            target = lookup.get(ref)
            if target is not None:
                target_type, target_val = target
                return _resolve(target_val, t_hint or target_type, depth + 1)
            return t_hint, val

        if "{" in stripped and "}" in stripped:
            def _sub(match: re.Match[str]) -> str:
                ref = match.group(1).strip().replace("/", ".").lower()
                target = lookup.get(ref)
                if target is None:
                    return match.group(0)
                _, resolved_sub = _resolve(target[1], target[0], depth + 1)
                return str(resolved_sub)

            return t_hint, _ALIAS_INLINE_RE.sub(_sub, stripped)

        return t_hint, val

    resolved_entries: list[tuple[list[str], str, Any]] = []
    for parts, t_hint, val in entries:
        final_type, final_val = _resolve(val, t_hint)
        resolved_entries.append((parts, final_type, final_val))
    return resolved_entries


def _classify_and_map_tokens(
    entries: list[tuple[list[str], str, Any]],
) -> tuple[dict[str, str], str]:
    """Map normalized token entries into BrickAITools CSS custom property tokens."""
    colors: list[tuple[list[str], str]] = []
    fonts: list[tuple[list[str], str]] = []
    dimensions: list[tuple[list[str], str]] = []
    easings: list[tuple[list[str], str]] = []
    fluid_scales: dict[str, str] = {}

    for parts, t_hint, val in entries:
        lower_parts = [p.lower().replace("_", "-") for p in parts]
        joined = "-".join(lower_parts)

        if isinstance(val, str) and "clamp(" in val:
            if "display" in joined:
                fluid_scales["--text-display"] = val.strip()
            elif "h1" in joined:
                fluid_scales["--text-h1"] = val.strip()
            elif "h2" in joined:
                fluid_scales["--text-h2"] = val.strip()
            elif "h3" in joined:
                fluid_scales["--text-h3"] = val.strip()
            elif "body" in joined:
                fluid_scales["--text-body"] = val.strip()
            elif "sm" in joined or "small" in joined:
                fluid_scales["--text-sm"] = val.strip()
            continue

        is_font_hint = (
            "font" in t_hint
            or "font" in joined
            or "typography" in joined
            or "typeface" in joined
        )
        is_radius_hint = (
            "radius" in t_hint
            or "radius" in joined
            or "radii" in joined
            or "rounded" in joined
            or "corner" in joined
        )
        is_ease_hint = "cubicbezier" in t_hint or "ease" in joined or "easing" in joined

        color_val = _normalize_color_value(val)
        if color_val is not None and not is_font_hint and not is_radius_hint:
            colors.append((lower_parts, color_val))
            continue

        if is_ease_hint:
            ease_val = _normalize_easing_value(val)
            if ease_val is not None:
                easings.append((lower_parts, ease_val))
                continue

        if is_font_hint or isinstance(val, list):
            font_val = _format_font_family(val)
            if font_val is not None:
                fonts.append((lower_parts, font_val))
                continue

        dim_val = _normalize_dimension_value(val)
        if dim_val is not None and (
            is_radius_hint or t_hint in {"dimension", "borderradius", "float", "number", "spacing"}
        ):
            dimensions.append((lower_parts, dim_val))
            continue

        if isinstance(val, str) and is_font_hint and val.strip():
            font_val = _format_font_family(val)
            if font_val is not None:
                fonts.append((lower_parts, font_val))

    def _pick_best(
        candidates: list[tuple[list[str], str]],
        include_groups: tuple[tuple[str, ...], ...],
        exclude_terms: tuple[str, ...] = (),
    ) -> str | None:
        for group in include_groups:
            for parts, val in candidates:
                joined = "-".join(parts)
                leaf = parts[-1]
                if exclude_terms and any(term in parts or term in joined for term in exclude_terms):
                    continue
                if leaf in group or joined in group:
                    return val
            for parts, val in candidates:
                joined = "-".join(parts)
                if exclude_terms and any(term in parts or term in joined for term in exclude_terms):
                    continue
                if any(term in joined for term in group):
                    return val
        return None

    tokens: dict[str, str] = {}

    bg = _pick_best(
        colors,
        (
            ("bg", "background", "color-bg", "bg-primary", "background-primary", "canvas", "page-bg", "base-bg"),
            ("page", "base", "root"),
        ),
        exclude_terms=("surface", "card", "panel", "accent", "fg", "foreground", "text", "muted", "border"),
    )
    fg = _pick_best(
        colors,
        (
            ("fg", "foreground", "color-fg", "text-primary", "fg-primary", "ink", "text", "color-text"),
            ("on-background", "on-surface", "body-text"),
        ),
        exclude_terms=("muted", "secondary", "subtle", "disabled", "placeholder", "accent", "bg", "surface"),
    )
    surface = _pick_best(
        colors,
        (
            ("surface", "bg-surface", "surface-default", "surface-primary", "card", "card-bg", "panel", "elevated"),
            ("surface-alt", "container"),
        ),
        exclude_terms=("fg", "foreground", "text", "accent", "border"),
    )
    muted = _pick_best(
        colors,
        (
            ("muted", "text-muted", "muted-foreground", "fg-muted", "text-secondary", "secondary-text", "subtle"),
            ("caption", "neutral-muted"),
        ),
        exclude_terms=("accent", "bg", "surface"),
    )
    accent = _pick_best(
        colors,
        (
            ("accent", "color-accent", "primary", "color-primary", "brand", "brand-primary"),
            ("cta", "highlight", "interactive", "link"),
        ),
        exclude_terms=("bg", "background", "surface", "fg", "foreground", "muted", "text"),
    )
    border = _pick_best(
        colors,
        (("border", "color-border", "border-default", "stroke", "divider"),),
    )

    is_dark = False
    if bg is not None:
        is_dark = _relative_luminance(bg) < 0.45
    elif fg is not None:
        is_dark = _relative_luminance(fg) > 0.55

    tokens["--bg"] = bg or ("#090d16" if is_dark else "#f7f6f2")
    is_dark = _relative_luminance(tokens["--bg"]) < 0.45
    tokens["--surface"] = surface or ("#141821" if is_dark else "#ffffff")
    tokens["--fg"] = fg or ("#f1f5f9" if is_dark else "#111214")
    tokens["--muted"] = muted or ("#94a3b8" if is_dark else "#52555c")
    tokens["--accent"] = accent or ("#38bdf8" if is_dark else "#2563eb")
    if border is not None:
        tokens["--border"] = border

    font_display = _pick_best(
        fonts,
        (
            ("font-display", "display", "heading", "headings", "title", "hero"),
            ("fontfamily-display", "fontfamily-heading", "font-heading"),
        ),
        exclude_terms=("body", "mono", "code"),
    )
    font_body = _pick_best(
        fonts,
        (
            ("font-body", "body", "sans", "base", "default", "text", "primary"),
            ("fontfamily-body", "fontfamily-sans", "font-sans"),
        ),
        exclude_terms=("display", "heading", "mono", "code"),
    )
    font_mono = _pick_best(
        fonts,
        (("font-mono", "mono", "monospace", "code", "fontfamily-mono"),),
    )

    if font_body is None and font_display is None and fonts:
        font_body = fonts[0][1]
        font_display = fonts[0][1]

    tokens["--font-display"] = (
        font_display
        or font_body
        or '"Space Grotesk", "Inter", system-ui, sans-serif'
    )
    tokens["--font-body"] = (
        font_body
        or font_display
        or '"Inter", "Helvetica Neue", system-ui, sans-serif'
    )
    if font_mono is not None:
        tokens["--font-mono"] = font_mono

    radius = _pick_best(
        dimensions,
        (
            ("radius", "border-radius", "radius-md", "radius-base", "radius-default", "card-radius"),
            ("borderradius-md", "borderradius-base", "borderradius-default", "md", "base", "default"),
        ),
        exclude_terms=("full", "pill"),
    )
    if radius is None and dimensions:
        for parts, dim_val in dimensions:
            joined = "-".join(parts)
            if any(term in joined for term in ("radius", "radii", "rounded", "corner")):
                radius = dim_val
                break
    tokens["--radius"] = radius or "12px"

    ease_motion = _pick_best(
        easings,
        (("ease-motion", "ease", "easing", "default"),),
    )
    tokens["--ease-motion"] = ease_motion or "cubic-bezier(0.22, 1, 0.36, 1)"

    for scale_key, scale_default in _DEFAULT_FLUID_SCALE.items():
        tokens[scale_key] = fluid_scales.get(scale_key, scale_default)

    return tokens, ("dark" if is_dark else "light")


def import_figma_tokens(
    figma_source: str | Path | dict[str, Any],
    name: str = "figma-theme",
    out_dir: str | Path | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Parse Figma Variables or W3C DTCG Design Tokens JSON into a BrickAITools preset."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Preset name must be a non-empty string.")
    clean_name = name.strip()
    if "/" in clean_name or "\\" in clean_name or "\x00" in clean_name or clean_name in (".", ".."):
        raise ValueError(f"Invalid preset name {name!r}; path separators are not allowed.")

    raw_data: dict[str, Any]
    source_label: str
    if isinstance(figma_source, dict):
        raw_data = figma_source
        source_label = "dict"
    elif isinstance(figma_source, (str, Path)):
        if isinstance(figma_source, str) and figma_source.lstrip().startswith("{"):
            parsed = json.loads(figma_source)
            if not isinstance(parsed, dict):
                raise ValueError("Figma token JSON must decode to a JSON object.")
            raw_data = parsed
            source_label = "json"
        else:
            resolved_src, _ = _resolve_bounded_path(figma_source, root)
            if not resolved_src.exists():
                raise FileNotFoundError(f"Figma token file not found: {resolved_src}")
            if not resolved_src.is_file():
                raise ValueError(f"Figma token source must be a file: {resolved_src}")
            parsed = json.loads(resolved_src.read_text(encoding="utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError(f"Figma token file must decode to a JSON object: {resolved_src}")
            raw_data = parsed
            source_label = str(resolved_src)
    else:
        raise ValueError("figma_source must be a dict, JSON string, or file path.")

    entries = _extract_figma_variables(raw_data)
    _walk_token_tree(raw_data, [], "", entries)
    if not entries:
        raise ValueError("No design tokens or Figma variables found in input.")

    resolved_entries = _resolve_dtcg_aliases(entries)
    tokens, theme = _classify_and_map_tokens(resolved_entries)

    preset_id = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "figma-theme"
    result: dict[str, Any] = {
        "ok": True,
        "id": preset_id,
        "name": clean_name,
        "theme": theme,
        "source": source_label,
        "imported_token_count": len(resolved_entries),
        "tokens": tokens,
        "scene_3d": {
            "bg_hex": tokens["--surface"],
            "accent_hex": tokens["--accent"],
            "wireframe_hex": tokens["--muted"],
        },
    }

    if out_dir is not None:
        target_dir, workspace_root = _resolve_bounded_path(out_dir, root, expect_dir=True)
        out_file, _ = resolve_within_root(f"{clean_name}.json", target_dir)
        if root is not None:
            out_file, _ = resolve_within_root(out_file, workspace_root)
        if out_file.is_symlink():
            raise ValueError(f"Refusing to write preset through symlink: {out_file}")
        target_dir.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        result["out_path"] = str(out_file)

    return result


def _detect_manifest_kind(manifest: dict[str, Any], manifest_path: Path) -> str:
    has_hero_or_sections = "hero_3d" in manifest or "sections" in manifest or "design_preset" in manifest
    has_video_scenes = isinstance(manifest.get("scenes"), list) and not has_hero_or_sections
    if has_video_scenes or manifest_path.name == "video.manifest.json":
        return "video"
    if has_hero_or_sections or manifest_path.name == "site.manifest.json":
        return "site"
    raise ValueError(
        f"Unsupported manifest structure in {manifest_path}: expected site.manifest.json or video.manifest.json."
    )


def attach_blender_glb(
    manifest_path: str | Path,
    glb_path: str | Path,
    *,
    scene_name: str | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Verify a Blender GLB asset (when present on disk) and attach it to a site or video manifest."""
    if root is not None:
        resolved_manifest, workspace_root = resolve_within_root(manifest_path, root)
        resolved_glb, _ = resolve_within_root(glb_path, workspace_root)
    else:
        raw_manifest = Path(manifest_path)
        if raw_manifest.is_absolute():
            manifest_resolved = raw_manifest.resolve()
            workspace_root = manifest_resolved.parent
            resolved_manifest, workspace_root = resolve_within_root(manifest_resolved, workspace_root)
        else:
            resolved_manifest, workspace_root = resolve_within_root(raw_manifest, Path.cwd().resolve())

        raw_glb = Path(glb_path)
        if not raw_glb.is_absolute() and not (workspace_root / raw_glb).exists():
            candidate = resolved_manifest.parent / raw_glb
            resolved_glb, _ = resolve_within_root(candidate, workspace_root)
        else:
            resolved_glb, _ = resolve_within_root(raw_glb, workspace_root)

    if not resolved_manifest.exists():
        raise FileNotFoundError(f"Manifest file not found: {resolved_manifest}")
    if not resolved_manifest.is_file():
        raise ValueError(f"Manifest path must be a regular file: {resolved_manifest}")

    glb_verified = False
    if resolved_glb.exists():
        if not resolved_glb.is_file():
            raise ValueError(f"GLB asset path is not a regular file: {resolved_glb}")
        with resolved_glb.open("rb") as fh:
            header = fh.read(4)
        if header != GLB_MAGIC:
            raise ValueError(
                f"Invalid GLB binary header in {resolved_glb}: expected {GLB_MAGIC!r}, got {header!r}."
            )
        glb_verified = True

    manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError(f"Manifest must decode to a JSON object: {resolved_manifest}")

    manifest_kind = _detect_manifest_kind(manifest, resolved_manifest)
    rel_glb = Path(os.path.relpath(resolved_glb, resolved_manifest.parent)).as_posix()
    clean_scene = scene_name.strip() if isinstance(scene_name, str) and scene_name.strip() else None

    target_scene_label: str
    if manifest_kind == "site":
        hero_3d = manifest.get("hero_3d")
        if not isinstance(hero_3d, dict):
            hero_3d = {}
            manifest["hero_3d"] = hero_3d
        hero_3d["enabled"] = True
        if hero_3d.get("engine") in (None, "none"):
            hero_3d["engine"] = "r3f"
        hero_3d["model_url"] = rel_glb
        raw_scene = hero_3d.get("scene")
        existing_scene = (
            raw_scene.strip()
            if isinstance(raw_scene, str) and raw_scene.strip()
            else None
        )
        chosen_scene = clean_scene or existing_scene or resolved_glb.stem or "blender-scene"
        hero_3d["scene"] = chosen_scene
        hero_3d.setdefault("reduced_motion_fallback", "static-poster")
        target_scene_label = chosen_scene
    else:
        scenes = manifest.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("video.manifest.json must contain a non-empty 'scenes' array.")
        target_scene: dict[str, Any] | None = None
        if clean_scene is not None:
            for item in scenes:
                if isinstance(item, dict) and item.get("id") == clean_scene:
                    target_scene = item
                    break
            if target_scene is None:
                available = [
                    str(item.get("id"))
                    for item in scenes
                    if isinstance(item, dict) and item.get("id")
                ]
                raise ValueError(
                    f"Scene {clean_scene!r} not found in {resolved_manifest}; available: {available}"
                )
        else:
            for item in scenes:
                if isinstance(item, dict):
                    target_scene = item
                    break
        if target_scene is None:
            raise ValueError("video.manifest.json scenes must contain at least one scene object.")
        target_scene["glb_asset"] = rel_glb
        target_scene_label = str(target_scene.get("id") or "scene-0")

    if resolved_manifest.is_symlink():
        raise ValueError(f"Refusing to write manifest through symlink: {resolved_manifest}")
    resolved_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "manifest_kind": manifest_kind,
        "manifest_path": str(resolved_manifest),
        "glb_path": str(resolved_glb),
        "model_url": rel_glb,
        "glb_verified": glb_verified,
        "scene": target_scene_label,
        "manifest": manifest,
    }
