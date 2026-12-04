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
