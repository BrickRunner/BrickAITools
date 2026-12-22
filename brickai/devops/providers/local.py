"""Bounded, read-only local repository provider adapter."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from brickai.core.paths import resolve_within_root
from brickai.devops.providers.base import ProviderAdapter, ProviderResult, ScanLimits

_BLOCKED_SECRET_FILES = frozenset(
    {
        ".env",
        ".env.local",
        ".env.production",
        ".env.staging",
        "id_rsa",
        "id_ed25519",
        "credentials.json",
    }
)


def _is_sensitive_filename(rel_posix: str) -> bool:
    name = Path(rel_posix).name.lower()
    if name in _BLOCKED_SECRET_FILES:
        return True
    if name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
        return True
    return False


class LocalRepoProvider(ProviderAdapter):
    """Read-only provider over a local filesystem repository with strict bounds."""

    provider_name = "local"
    capabilities = frozenset(
        {
            "validate_connection",
            "get_repository_metadata",
            "list_tree",
            "read_file",
            "list_workflows",
        }
    )

    def __init__(self, root: Path | str | None = None) -> None:
        self.default_root = Path(root).resolve() if root is not None else None

    def _resolve_repo(self, repo_ref: str) -> Path:
        raw = Path(repo_ref).resolve()
        if self.default_root is not None:
            resolved, _ = resolve_within_root(raw, self.default_root)
            return resolved
        return raw

    def validate_connection(self) -> ProviderResult:
        if self.default_root is not None and not self.default_root.is_dir():
            return ProviderResult.failure("not_found", f"Local directory not found: {self.default_root}")
        return ProviderResult.success({"provider": "local", "read_only": True})

    def get_repository_metadata(self, repo_ref: str) -> ProviderResult:
        root = self._resolve_repo(repo_ref)
        if not root.is_dir():
            return ProviderResult.failure("not_found", f"Repository directory not found: {root}")
        default_branch = "main"
        head_file = root / ".git" / "HEAD"
        if head_file.is_file():
            try:
                head = head_file.read_text(encoding="utf-8", errors="replace").strip()
                if head.startswith("ref: refs/heads/"):
                    default_branch = head.removeprefix("ref: refs/heads/")
            except OSError:
                pass
        return ProviderResult.success(
            {
                "id": root.name,
                "name": root.name,
                "url": str(root),
                "default_branch": default_branch,
                "provider": "local",
            }
        )

    def list_tree(self, repo_ref: str, *, limits: ScanLimits | None = None) -> ProviderResult:
        cfg = limits or ScanLimits()
        root = self._resolve_repo(repo_ref)
        if not root.is_dir():
            return ProviderResult.failure("not_found", f"Repository directory not found: {root}")

        entries: list[dict[str, Any]] = []
        truncated = False
        truncated_reason = ""
        start = time.monotonic()

        for current, dirs, files in os.walk(root, followlinks=False):
            if time.monotonic() - start > cfg.max_seconds:
                truncated = True
                truncated_reason = "time_limit_exceeded"
                break
            rel_dir = Path(current).relative_to(root)
            depth = len(rel_dir.parts)
            dirs[:] = sorted(
                d for d in dirs if d not in cfg.skip_dirs and not (Path(current) / d).is_symlink()
            )
            if depth >= cfg.max_depth:
                if dirs:
                    truncated = True
                    truncated_reason = "depth_limit_exceeded"
                dirs[:] = []

            for name in sorted(files):
                if len(entries) >= cfg.max_files:
                    truncated = True
                    truncated_reason = "file_limit_exceeded"
                    break
                full = Path(current) / name
                if full.is_symlink():
                    continue
                try:
                    resolved = full.resolve(strict=True)
                    if not resolved.is_relative_to(root):
                        continue
                    size = resolved.stat().st_size
                except (OSError, RuntimeError):
                    continue
                rel_posix = full.relative_to(root).as_posix()
                entries.append(
                    {
                        "path": rel_posix,
                        "size": size,
                        "sensitive_skipped": _is_sensitive_filename(rel_posix),
                    }
                )
            if truncated:
                break

        return ProviderResult.success(
            {
                "files": entries,
                "truncated": truncated,
                "truncated_reason": truncated_reason,
                "scanned_count": len(entries),
            }
        )

    def read_file(self, repo_ref: str, path: str, *, max_bytes: int = 262_144) -> ProviderResult:
        root = self._resolve_repo(repo_ref)
        rel_posix = Path(path).as_posix()
        if _is_sensitive_filename(rel_posix):
            return ProviderResult.failure("sensitive_file_blocked", f"Refusing to read sensitive file: {rel_posix}")
        try:
            target, _ = resolve_within_root(path, root)
        except ValueError as exc:
            return ProviderResult.failure("path_traversal_blocked", str(exc))
        if not target.is_file() or target.is_symlink():
            return ProviderResult.failure("not_found", f"File not found: {rel_posix}")
        try:
            with target.open("rb") as fh:
                raw = fh.read(max_bytes + 1)
            truncated = len(raw) > max_bytes
            text = raw[:max_bytes].decode("utf-8", errors="replace")
            return ProviderResult.success({"path": rel_posix, "content": text, "truncated": truncated})
        except OSError as exc:
            return ProviderResult.failure("read_error", str(exc))

    def list_workflows(self, repo_ref: str) -> ProviderResult:
        root = self._resolve_repo(repo_ref)
        wf_dir = root / ".github" / "workflows"
        if not wf_dir.is_dir():
            return ProviderResult.success({"workflows": []})
        items: list[dict[str, Any]] = []
        for entry in sorted(wf_dir.iterdir()):
            if entry.is_file() and entry.suffix.lower() in {".yml", ".yaml"} and not entry.is_symlink():
                items.append(
                    {
                        "name": entry.stem,
                        "path": entry.relative_to(root).as_posix(),
                    }
                )
        return ProviderResult.success({"workflows": items})
