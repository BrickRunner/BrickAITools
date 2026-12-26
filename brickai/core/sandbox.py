"""Ephemeral isolated sandbox runner (Docker/Podman container or temporary git worktree)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from brickai.core.autofix import _strip_noisy_output
from brickai.core.paths import repo_root
from brickai.core.policy_guard import PolicyViolation, validate_command

VALID_BACKENDS: tuple[str, ...] = ("auto", "docker", "podman", "worktree")
DEFAULT_IMAGE = "python:3.11-slim"


def _detect_container_runtime(preferred: str) -> str | None:
    if preferred in {"docker", "podman"}:
        return shutil.which(preferred)
    return shutil.which("docker") or shutil.which("podman")


def build_container_argv(
    runtime_bin: str,
    command: str,
    workspace_root: Path,
    *,
    image: str = DEFAULT_IMAGE,
    allow_network: bool = False,
    memory_limit: str = "1g",
    cpus: str = "2",
    pids_limit: int = 128,
    read_only_workspace: bool = False,
) -> list[str]:
    """Build hardened container invocation with resource limits and network isolation."""
    mount_mode = "ro" if read_only_workspace else "rw"
    argv = [
        runtime_bin,
        "run",
        "--rm",
        "--init",
        f"--memory={memory_limit}",
        f"--cpus={cpus}",
        f"--pids-limit={pids_limit}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "-v",
        f"{workspace_root}:/workspace:{mount_mode}",
        "-w",
        "/workspace",
    ]
    if not allow_network:
        argv.append("--network=none")
    argv.extend([image, "sh", "-lc", command])
    return argv


def run_in_sandbox(
    command: str,
    *,
    root: Path | str | None = None,
    backend: str = "auto",
    image: str = DEFAULT_IMAGE,
    allow_network: bool = False,
    memory_limit: str = "1g",
    cpus: str = "2",
    pids_limit: int = 128,
    read_only_workspace: bool = False,
    timeout: int = 120,
    dry_run: bool = False,
    runner: Any = None,
) -> dict[str, Any]:
    """Validate and execute a command inside an ephemeral container or isolated git worktree."""
    if not isinstance(command, str) or not command.strip():
        return {"ok": False, "code": "EMPTY_COMMAND", "message": "command must be a non-empty string."}
    if backend not in VALID_BACKENDS:
        return {
            "ok": False,
            "code": "INVALID_BACKEND",
            "message": f"Unsupported sandbox backend {backend!r}; expected one of {VALID_BACKENDS}.",
        }

    try:
        validate_command(command)
    except PolicyViolation as exc:
        return {
            "ok": False,
            "code": exc.code,
            "message": exc.message,
            "remediation": exc.remediation,
        }

    workspace_root = Path(root).resolve() if root is not None else repo_root()
    exec_fn = runner or subprocess.run

    if backend in {"auto", "docker", "podman"}:
        runtime_bin = _detect_container_runtime(backend)
        if runtime_bin:
            chosen = Path(runtime_bin).name
            argv = build_container_argv(
                runtime_bin,
                command,
                workspace_root,
                image=image,
                allow_network=allow_network,
                memory_limit=memory_limit,
                cpus=cpus,
                pids_limit=pids_limit,
                read_only_workspace=read_only_workspace,
            )
            if dry_run:
                return {
                    "ok": True,
                    "backend": chosen,
                    "dry_run": True,
                    "argv": argv,
                    "network_isolated": not allow_network,
                }
            try:
                proc = exec_fn(
                    argv,
                    cwd=str(workspace_root),
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                return {
                    "ok": False,
                    "backend": chosen,
                    "code": "SANDBOX_EXECUTION_FAILED",
                    "message": str(exc),
                }
            combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p and p.strip())
            return {
                "ok": proc.returncode == 0,
                "backend": chosen,
                "returncode": proc.returncode,
                "network_isolated": not allow_network,
                "output": _strip_noisy_output(combined),
            }
        if backend in {"docker", "podman"}:
            return {
                "ok": False,
                "backend": backend,
                "code": "CONTAINER_RUNTIME_UNAVAILABLE",
                "message": f"Requested sandbox backend '{backend}' is not installed on PATH.",
                "remediation": f"Install {backend} or run with backend='worktree' for local git worktree isolation.",
            }

    # Worktree ephemeral fallback (explicit or auto when docker/podman absent)
    if not (workspace_root / ".git").exists():
        return {
            "ok": False,
            "backend": "worktree",
            "code": "NOT_A_GIT_REPO",
            "message": f"Worktree sandbox requires a git repository at '{workspace_root}'.",
        }

    if dry_run:
        return {
            "ok": True,
            "backend": "worktree",
            "dry_run": True,
            "command": command,
            "network_isolated": False,
            "note": "Runs in a detached temporary git worktree and removes it on exit.",
        }

    with tempfile.TemporaryDirectory(prefix="brickai-sandbox-") as tmp_dir:
        wt_path = Path(tmp_dir) / "wt"
        add_proc = exec_fn(
            ["git", "worktree", "add", "--detach", str(wt_path), "HEAD"],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if add_proc.returncode != 0:
            return {
                "ok": False,
                "backend": "worktree",
                "code": "WORKTREE_CREATE_FAILED",
                "message": (add_proc.stderr or add_proc.stdout or "git worktree add failed").strip(),
            }
        try:
            proc = exec_fn(
                ["sh", "-lc", command],
                cwd=str(wt_path),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {
                "ok": False,
                "backend": "worktree",
                "code": "SANDBOX_EXECUTION_FAILED",
                "message": str(exc),
            }
        finally:
            exec_fn(
                ["git", "worktree", "remove", "--force", str(wt_path)],
                cwd=str(workspace_root),
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p and p.strip())
    return {
        "ok": proc.returncode == 0,
        "backend": "worktree",
        "returncode": proc.returncode,
        "network_isolated": False,
        "output": _strip_noisy_output(combined),
    }
