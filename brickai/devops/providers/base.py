"""Provider-neutral adapter contract for BDI (Section 6.6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderResult:
    ok: bool
    data: Any = None
    error_code: str = ""
    error_message: str = ""
    rate_limit_remaining: int | None = None
    provider_outage: bool = False

    @classmethod
    def success(cls, data: Any, *, rate_limit_remaining: int | None = None) -> "ProviderResult":
        return cls(ok=True, data=data, rate_limit_remaining=rate_limit_remaining)

    @classmethod
    def failure(
        cls,
        error_code: str,
        error_message: str,
        *,
        provider_outage: bool = False,
        rate_limit_remaining: int | None = None,
    ) -> "ProviderResult":
        return cls(
            ok=False,
            error_code=error_code,
            error_message=error_message,
            provider_outage=provider_outage,
            rate_limit_remaining=rate_limit_remaining,
        )

    @classmethod
    def unsupported(cls, capability: str, provider: str) -> "ProviderResult":
        return cls(
            ok=False,
            error_code="unsupported_capability",
            error_message=f"Provider '{provider}' does not support capability '{capability}'.",
        )


@dataclass
class ScanLimits:
    max_files: int = 2000
    max_depth: int = 10
    max_file_bytes: int = 262_144  # 256 KiB
    max_seconds: float = 15.0
    skip_dirs: frozenset[str] = field(
        default_factory=lambda: frozenset(
            {
                ".git",
                "node_modules",
                ".venv",
                "venv",
                "__pycache__",
                "dist",
                "build",
                ".mypy_cache",
                ".pytest_cache",
                ".ruff_cache",
                ".next",
                "coverage",
            }
        )
    )


class ProviderAdapter:
    """Base contract for source-control and CI/CD providers."""

    provider_name: str = "base"
    capabilities: frozenset[str] = frozenset()

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    def validate_connection(self) -> ProviderResult:
        return ProviderResult.unsupported("validate_connection", self.provider_name)

    def get_repository_metadata(self, repo_ref: str) -> ProviderResult:
        return ProviderResult.unsupported("get_repository_metadata", self.provider_name)

    def list_tree(self, repo_ref: str, *, limits: ScanLimits | None = None) -> ProviderResult:
        return ProviderResult.unsupported("list_tree", self.provider_name)

    def read_file(self, repo_ref: str, path: str, *, max_bytes: int = 262_144) -> ProviderResult:
        return ProviderResult.unsupported("read_file", self.provider_name)

    def list_workflows(self, repo_ref: str) -> ProviderResult:
        return ProviderResult.unsupported("list_workflows", self.provider_name)

    def get_run_summary(self, repo_ref: str, run_id: str) -> ProviderResult:
        return ProviderResult.unsupported("get_run_summary", self.provider_name)

    def get_run_logs(self, repo_ref: str, run_id: str) -> ProviderResult:
        return ProviderResult.unsupported("get_run_logs", self.provider_name)

    def create_branch(self, repo_ref: str, branch_name: str, base_branch: str) -> ProviderResult:
        return ProviderResult.unsupported("create_branch", self.provider_name)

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
        return ProviderResult.unsupported("upsert_file_on_branch", self.provider_name)

    def create_draft_pull_request(
        self,
        repo_ref: str,
        title: str,
        body: str,
        head_branch: str,
        base_branch: str,
    ) -> ProviderResult:
        return ProviderResult.unsupported("create_draft_pull_request", self.provider_name)

    def verify_webhook(
        self,
        payload: bytes,
        headers: dict[str, str],
        secret: str,
    ) -> ProviderResult:
        return ProviderResult.unsupported("verify_webhook", self.provider_name)

    def get_deployment_status(self, repo_ref: str, deployment_id: str) -> ProviderResult:
        return ProviderResult.unsupported("get_deployment_status", self.provider_name)
