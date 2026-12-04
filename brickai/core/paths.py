"""Repository root and path resolution helpers."""

from __future__ import annotations

from pathlib import Path


def repo_root(start: Path | str | None = None) -> Path:
    """Resolve the repository root by walking upward for pyproject.toml or manifests/."""
    if start is not None:
        current = Path(start).resolve()
        if current.is_file():
            current = current.parent
        for candidate in (current, *current.parents):
            if (candidate / "pyproject.toml").is_file() or (candidate / "manifests").is_dir():
                return candidate
    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "pyproject.toml").is_file() or (candidate / "manifests").is_dir():
            return candidate
    return here.parents[2]


def resolve_within_root(path: Path | str, root: Path | str | None = None) -> tuple[Path, Path]:
    """Resolve ``path`` inside ``root`` (defaulting to ``repo_root()``), rejecting escapes."""
    workspace_root = Path(root).resolve() if root is not None else repo_root().resolve()
    raw = Path(path)
    candidate = raw if raw.is_absolute() else workspace_root / raw
    resolved = candidate.resolve()
    if not resolved.is_relative_to(workspace_root):
        raise ValueError(
            f"Path '{path}' resolves outside workspace root '{workspace_root}'"
        )
    return resolved, workspace_root
