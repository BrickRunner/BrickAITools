"""Atomic, secret-redacted task checkpoint persistence under .brickai/checkpoints."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from brickai.core import policy_guard
except ModuleNotFoundError:  # direct script execution fallback
    import policy_guard  # type: ignore[no-redef]

TASK_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
VALID_STATUSES: tuple[str, ...] = ("in_progress", "blocked", "completed")
SCHEMA_FIELDS: frozenset[str] = frozenset(
    {
        "task_id",
        "spec_approved",
        "spec_summary",
        "phase",
        "agent",
        "status",
        "next_steps",
        "artifacts",
        "locked_test_paths",
        "allowed_write_scope",
        "retry_count",
        "max_retries",
        "updated_at",
    }
)


def _resolve_workspace_root(root: str | Path | None) -> Path:
    if root is not None:
        return Path(root).resolve(strict=False)
    cwd = Path.cwd().resolve(strict=False)
    for candidate in (cwd, *cwd.parents):
        if (
            (candidate / "pyproject.toml").is_file()
            or (candidate / "manifests").is_dir()
            or (candidate / ".git").exists()
            or (candidate / ".brickai").is_dir()
        ):
            return candidate
    return cwd


def _validate_task_id(task_id: str) -> str:
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise ValueError(
            f"Invalid task_id {task_id!r}; must match ^[a-zA-Z0-9_-]+$."
        )
    return task_id


def _checkpoints_dir(workspace_root: Path, *, write: bool) -> Path:
    return policy_guard.validate_workspace_path(
        Path(".brickai") / "checkpoints",
        workspace_root,
        mode="workspace-write" if write else "read-only",
        write=write,
    )


def _checkpoint_path(task_id: str, workspace_root: Path, *, write: bool) -> Path:
    _validate_task_id(task_id)
    return policy_guard.validate_workspace_path(
        Path(".brickai") / "checkpoints" / f"{task_id}.json",
        workspace_root,
        mode="workspace-write" if write else "read-only",
        write=write,
    )


def _validate_str_field(data: Mapping[str, Any], key: str, default: str = "") -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise ValueError(f"Checkpoint field {key!r} must be a string.")
    return policy_guard.redact_secrets(value)


def _validate_str_list_field(data: Mapping[str, Any], key: str) -> list[str]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"Checkpoint field {key!r} must be a list of strings.")
    return [policy_guard.redact_secrets(item) for item in value]


def _validate_int_field(data: Mapping[str, Any], key: str, default: int, *, minimum: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"Checkpoint field {key!r} must be an integer >= {minimum}.")
    return value


def _normalize_checkpoint(task_id: str, data: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        raise ValueError("Checkpoint data must be a mapping.")

    unexpected = set(data.keys()) - SCHEMA_FIELDS
    if unexpected:
        raise ValueError(f"Unexpected checkpoint fields: {sorted(unexpected)}")

    if "task_id" in data and data["task_id"] != task_id:
        raise ValueError("Checkpoint data['task_id'] must match task_id argument.")

    spec_approved = data.get("spec_approved", False)
    if not isinstance(spec_approved, bool):
        raise ValueError("Checkpoint field 'spec_approved' must be a boolean.")

    status = data.get("status", "in_progress")
    if not isinstance(status, str) or status not in VALID_STATUSES:
        raise ValueError(
            f"Checkpoint field 'status' must be one of {VALID_STATUSES}; got {status!r}."
        )

    return {
        "task_id": task_id,
        "spec_approved": spec_approved,
        "spec_summary": _validate_str_field(data, "spec_summary"),
        "phase": _validate_str_field(data, "phase"),
        "agent": _validate_str_field(data, "agent"),
        "status": status,
        "next_steps": _validate_str_list_field(data, "next_steps"),
        "artifacts": _validate_str_list_field(data, "artifacts"),
        "locked_test_paths": _validate_str_list_field(data, "locked_test_paths"),
        "allowed_write_scope": _validate_str_list_field(data, "allowed_write_scope"),
        "retry_count": _validate_int_field(data, "retry_count", 0, minimum=0),
        "max_retries": _validate_int_field(data, "max_retries", 2, minimum=1),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def save_checkpoint(
    task_id: str,
    data: Mapping[str, Any],
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate, redact secrets from, and atomically save a task checkpoint."""
    _validate_task_id(task_id)
    workspace_root = _resolve_workspace_root(root)
    record = _normalize_checkpoint(task_id, data)

    checkpoints_dir = _checkpoints_dir(workspace_root, write=True)
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    target_path = _checkpoint_path(task_id, workspace_root, write=True)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=checkpoints_dir,
            prefix=f".{task_id}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(record, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise

    return record


def load_checkpoint(
    task_id: str,
    root: str | Path | None = None,
) -> dict[str, Any] | None:
    """Load a checkpoint by task_id, returning None if it does not exist."""
    _validate_task_id(task_id)
    workspace_root = _resolve_workspace_root(root)
    target_path = _checkpoint_path(task_id, workspace_root, write=False)
    if not target_path.is_file():
        return None
    loaded = json.loads(target_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"Checkpoint file {str(target_path)!r} must contain a JSON object.")
    return loaded


def list_checkpoints(root: str | Path | None = None) -> list[dict[str, Any]]:
    """Return all saved checkpoints under workspace_root, newest first."""
    workspace_root = _resolve_workspace_root(root)
    checkpoints_dir = _checkpoints_dir(workspace_root, write=False)
    if not checkpoints_dir.is_dir():
        return []

    items: list[dict[str, Any]] = []
    for path in sorted(checkpoints_dir.glob("*.json")):
        task_id = path.stem
        if not TASK_ID_RE.fullmatch(task_id):
            continue
        safe_path = policy_guard.validate_workspace_path(
            path,
            workspace_root,
            mode="read-only",
            write=False,
        )
        if not safe_path.is_file():
            continue
        loaded = json.loads(safe_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            items.append(loaded)

    items.sort(
        key=lambda item: (str(item.get("updated_at", "")), str(item.get("task_id", ""))),
        reverse=True,
    )
    return items
