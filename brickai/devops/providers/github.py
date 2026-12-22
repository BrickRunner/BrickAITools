"""GitHub REST API v3 adapter (stdlib urllib) with webhook HMAC verification."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
from typing import Any, Callable, Optional

from brickai.core.policy_guard import redact_secrets
from brickai.devops.providers.base import ProviderAdapter, ProviderResult, ScanLimits

ALLOWED_WEBHOOK_EVENTS: frozenset[str] = frozenset(
    {
        "workflow_run",
        "workflow_job",
        "check_run",
        "check_suite",
        "pull_request",
        "push",
        "deployment",
        "deployment_status",
        "release",
        "ping",
    }
)

MAX_WEBHOOK_BYTES = 2 * 1024 * 1024  # 2 MiB

HttpTransport = Callable[[str, str, dict[str, str], Optional[bytes]], tuple[int, dict[str, str], bytes]]


def _default_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, resp_headers, resp.read()
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        return exc.code, resp_headers, exc.read() if exc.fp else b""


class GitHubProvider(ProviderAdapter):
    """GitHub provider adapter with least-privilege, safe error handling, and injectable transport."""

    provider_name = "github"
    capabilities = frozenset(
        {
            "validate_connection",
            "get_repository_metadata",
            "list_tree",
            "read_file",
            "list_workflows",
            "get_run_summary",
            "get_run_logs",
            "create_branch",
            "upsert_file_on_branch",
            "create_draft_pull_request",
            "verify_webhook",
            "get_deployment_status",
        }
    )

    def __init__(
        self,
        *,
        token: str | None = None,
        api_base: str = "https://api.github.com",
        transport: HttpTransport | None = None,
    ) -> None:
        self._token = token or ""
        self.api_base = api_base.rstrip("/")
        self._transport = transport or _default_transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "BrickAITools-BDI/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _request(
        self, method: str, path: str, *, payload: dict[str, Any] | None = None
    ) -> ProviderResult:
        url = f"{self.api_base}{path}"
        headers = self._headers()
        body: bytes | None = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        try:
            status, resp_headers, raw = self._transport(method, url, headers, body)
        except Exception as exc:
            return ProviderResult.failure(
                "provider_outage",
                redact_secrets(f"GitHub API request failed: {type(exc).__name__}: {exc}"),
                provider_outage=True,
            )

        remaining_raw = resp_headers.get("x-ratelimit-remaining")
        remaining = int(remaining_raw) if remaining_raw and remaining_raw.isdigit() else None

        if status == 403 and remaining == 0:
            return ProviderResult.failure(
                "rate_limited",
                "GitHub API rate limit exceeded.",
                provider_outage=True,
                rate_limit_remaining=0,
            )
        if status == 401:
            return ProviderResult.failure(
                "invalid_credentials",
                "GitHub authentication failed. Check token scopes and expiration.",
                rate_limit_remaining=remaining,
            )
        if status == 404:
            return ProviderResult.failure(
                "not_found",
                "GitHub resource not found or inaccessible with current scopes.",
                rate_limit_remaining=remaining,
            )
        if status >= 500:
            return ProviderResult.failure(
                "provider_outage",
                f"GitHub API returned server error HTTP {status}.",
                provider_outage=True,
                rate_limit_remaining=remaining,
            )
        if status >= 400:
            msg = f"GitHub API error HTTP {status}."
            try:
                err_json = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(err_json, dict) and err_json.get("message"):
                    msg = redact_secrets(str(err_json["message"]))
            except json.JSONDecodeError:
                pass
            return ProviderResult.failure("api_error", msg, rate_limit_remaining=remaining)

        try:
            data = json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
        except json.JSONDecodeError:
            data = {"raw": redact_secrets(raw.decode("utf-8", errors="replace"))}
        return ProviderResult.success(data, rate_limit_remaining=remaining)

    def validate_connection(self) -> ProviderResult:
        if not self._token:
            return ProviderResult.failure("missing_credentials", "No GitHub token configured.")
        res = self._request("GET", "/user")
        if not res.ok:
            return res
        login = res.data.get("login", "") if isinstance(res.data, dict) else ""
        return ProviderResult.success(
            {"provider": "github", "login": login},
            rate_limit_remaining=res.rate_limit_remaining,
        )

    def get_repository_metadata(self, repo_ref: str) -> ProviderResult:
        res = self._request("GET", f"/repos/{repo_ref}")
        if not res.ok:
            return res
        d = res.data if isinstance(res.data, dict) else {}
        return ProviderResult.success(
            {
                "id": str(d.get("id", repo_ref)),
                "name": str(d.get("full_name", repo_ref)),
                "url": str(d.get("html_url", f"https://github.com/{repo_ref}")),
                "default_branch": str(d.get("default_branch", "main")),
                "private": bool(d.get("private", False)),
                "provider": "github",
            },
            rate_limit_remaining=res.rate_limit_remaining,
        )

    def list_tree(self, repo_ref: str, *, limits: ScanLimits | None = None) -> ProviderResult:
        cfg = limits or ScanLimits()
        meta = self.get_repository_metadata(repo_ref)
        if not meta.ok:
            return meta
        branch = meta.data["default_branch"]
        res = self._request("GET", f"/repos/{repo_ref}/git/trees/{branch}?recursive=1")
        if not res.ok:
            return res
        tree = res.data.get("tree", []) if isinstance(res.data, dict) else []
        entries: list[dict[str, Any]] = []
        truncated = bool(res.data.get("truncated", False)) if isinstance(res.data, dict) else False
        for item in tree:
            if not isinstance(item, dict) or item.get("type") != "blob":
                continue
            path = str(item.get("path", ""))
            if any(part in cfg.skip_dirs for part in path.split("/")):
                continue
            if len(entries) >= cfg.max_files:
                truncated = True
                break
            entries.append({"path": path, "size": int(item.get("size", 0))})
        return ProviderResult.success(
            {"files": entries, "truncated": truncated, "scanned_count": len(entries)},
            rate_limit_remaining=res.rate_limit_remaining,
        )

    def read_file(self, repo_ref: str, path: str, *, max_bytes: int = 262_144) -> ProviderResult:
        if ".." in path.split("/"):
            return ProviderResult.failure("path_traversal_blocked", f"Invalid path: {path}")
        res = self._request("GET", f"/repos/{repo_ref}/contents/{path.lstrip('/')}")
        if not res.ok:
            return res
        d = res.data if isinstance(res.data, dict) else {}
        content_b64 = str(d.get("content", ""))
        if d.get("encoding") == "base64":
            decoded = base64.b64decode(content_b64.encode("ascii"), validate=False)
        else:
            decoded = content_b64.encode("utf-8", errors="replace")
        truncated = len(decoded) > max_bytes
        return ProviderResult.success(
            {
                "path": path,
                "content": decoded[:max_bytes].decode("utf-8", errors="replace"),
                "truncated": truncated,
                "sha": d.get("sha", ""),
            },
            rate_limit_remaining=res.rate_limit_remaining,
        )

    def list_workflows(self, repo_ref: str) -> ProviderResult:
        res = self._request("GET", f"/repos/{repo_ref}/actions/workflows")
        if not res.ok:
            return res
        raw_wf = res.data.get("workflows", []) if isinstance(res.data, dict) else []
        items = [
            {
                "id": str(w.get("id", "")),
                "name": str(w.get("name", "")),
                "path": str(w.get("path", "")),
                "state": str(w.get("state", "")),
            }
            for w in raw_wf
            if isinstance(w, dict)
        ]
        return ProviderResult.success({"workflows": items}, rate_limit_remaining=res.rate_limit_remaining)

    def get_run_summary(self, repo_ref: str, run_id: str) -> ProviderResult:
        res = self._request("GET", f"/repos/{repo_ref}/actions/runs/{run_id}")
        if not res.ok:
            return res
        d = res.data if isinstance(res.data, dict) else {}
        return ProviderResult.success(
            {
                "provider_run_id": str(d.get("id", run_id)),
                "workflow_name": str(d.get("name", "")),
                "status": str(d.get("status", "")),
                "conclusion": str(d.get("conclusion") or ""),
                "commit_sha": str(d.get("head_sha", "")),
                "branch": str(d.get("head_branch", "")),
                "provider_url": str(d.get("html_url", "")),
                "actor": str((d.get("actor") or {}).get("login", "")),
                "started_at": str(d.get("run_started_at") or d.get("created_at") or ""),
                "completed_at": d.get("updated_at"),
            },
            rate_limit_remaining=res.rate_limit_remaining,
        )

    def create_branch(self, repo_ref: str, branch_name: str, base_branch: str) -> ProviderResult:
        if branch_name in {"main", "master"}:
            return ProviderResult.failure(
                "protected_branch_blocked",
                f"Refusing to create/overwrite protected branch '{branch_name}'.",
            )
        ref_res = self._request("GET", f"/repos/{repo_ref}/git/ref/heads/{base_branch}")
        if not ref_res.ok:
            return ref_res
        sha = str(((ref_res.data or {}).get("object") or {}).get("sha", ""))
        if not sha:
            return ProviderResult.failure("missing_base_sha", f"Could not resolve base branch '{base_branch}'.")
        return self._request(
            "POST",
            f"/repos/{repo_ref}/git/refs",
            payload={"ref": f"refs/heads/{branch_name}", "sha": sha},
        )

    def upsert_file_on_branch(
        self,
        repo_ref: str,
        branch_name: str,
        path: str,
        content: str,
        message: str,
        *,
        default_branch: str = "main",
    ) -> ProviderResult:
        if branch_name in {"main", "master", default_branch}:
            return ProviderResult.failure(
                "protected_branch_blocked",
                f"Direct writes to default/protected branch '{branch_name}' are prohibited.",
            )
        if ".." in path.split("/"):
            return ProviderResult.failure("path_traversal_blocked", f"Invalid path: {path}")

        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        payload: dict[str, Any] = {
            "message": redact_secrets(message),
            "content": encoded,
            "branch": branch_name,
        }
        existing = self._request("GET", f"/repos/{repo_ref}/contents/{path.lstrip('/')}?ref={branch_name}")
        if existing.ok and isinstance(existing.data, dict) and existing.data.get("sha"):
            payload["sha"] = existing.data["sha"]
        return self._request("PUT", f"/repos/{repo_ref}/contents/{path.lstrip('/')}", payload=payload)

    def create_draft_pull_request(
        self,
        repo_ref: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str,
    ) -> ProviderResult:
        return self._request(
            "POST",
            f"/repos/{repo_ref}/pulls",
            payload={
                "title": redact_secrets(title),
                "body": redact_secrets(body),
                "head": head_branch,
                "base": base_branch,
                "draft": True,
            },
        )

    def verify_webhook(
        self,
        payload: bytes,
        headers: dict[str, str],
        secret: str,
    ) -> ProviderResult:
        if len(payload) > MAX_WEBHOOK_BYTES:
            return ProviderResult.failure("payload_too_large", "Webhook payload exceeds 2 MiB limit.")
        if not secret:
            return ProviderResult.failure("webhook_secret_missing", "Webhook secret is not configured.")
        norm_headers = {k.lower(): v for k, v in headers.items()}
        sig = norm_headers.get("x-hub-signature-256", "")
        if not sig.startswith("sha256="):
            return ProviderResult.failure("invalid_signature", "Missing or malformed X-Hub-Signature-256 header.")
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return ProviderResult.failure("invalid_signature", "Webhook HMAC signature verification failed.")
        event_name = norm_headers.get("x-github-event", "")
        if event_name not in ALLOWED_WEBHOOK_EVENTS:
            return ProviderResult.failure("event_not_allowed", f"Webhook event '{event_name}' is not allowlisted.")
        delivery_id = norm_headers.get("x-github-delivery", "")
        if not delivery_id:
            return ProviderResult.failure("missing_delivery_id", "Missing X-GitHub-Delivery header.")
        return ProviderResult.success({"event": event_name, "delivery_id": delivery_id})

    def get_deployment_status(self, repo_ref: str, deployment_id: str) -> ProviderResult:
        return self._request("GET", f"/repos/{repo_ref}/deployments/{deployment_id}/statuses")
