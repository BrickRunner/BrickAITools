"""Policy enforcement, secret redaction, SSRF URL checks, and command guards."""

from __future__ import annotations

import ipaddress
import re
import shlex
import socket
from pathlib import Path
from urllib.parse import urlsplit

SANDBOX_MODES: tuple[str, ...] = ("read-only", "workspace-write", "gated-network")
DEFAULT_SANDBOX_MODE = "workspace-write"
REDACTED = "[REDACTED]"

_PRIVATE_KEY_BLOCK_RE = re.compile(
    r"-----BEGIN\s+(?:[A-Z0-9]+\s+)*PRIVATE KEY-----"
    r"[\s\S]*?"
    r"-----END\s+(?:[A-Z0-9]+\s+)*PRIVATE KEY-----",
    re.IGNORECASE,
)
_PRIVATE_KEY_UNCLOSED_RE = re.compile(
    r"-----BEGIN\s+(?:[A-Z0-9]+\s+)*PRIVATE KEY-----"
    r"(?:[^\r\n]*(?:\r?\n[A-Za-z0-9+/=]{16,})*)*",
    re.IGNORECASE,
)
_AWS_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:AKIA[0-9A-Za-z]{12,}|ASIA[0-9A-Z]{16})(?![A-Za-z0-9])"
)
_GITHUB_PAT_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,})"
    r"(?![A-Za-z0-9_])"
)
_OPENAI_ANTHROPIC_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{14,}(?![A-Za-z0-9_-])"
)
_GOOGLE_API_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{16,}(?![A-Za-z0-9_-])"
)
_BEARER_TOKEN_RE = re.compile(
    r"(?i)(\bBearer\s+)(?!\[REDACTED\])([^\s\"'`,;\]\}]+)"
)
_SENSITIVE_KEY_NAMES = (
    r"[A-Za-z0-9_]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|"
    r"auth[_-]?token|refresh[_-]?token|private[_-]?key|token)"
)
_KV_QUOTED_RE = re.compile(
    rf"(?i)(\b{_SENSITIVE_KEY_NAMES}\b\s*[:=]\s*)"
    r"([\"'])(?!\[REDACTED\])(?:\\.|(?!\2)[^\r\n])+\2"
)
_KV_UNQUOTED_RE = re.compile(
    rf"(?i)(\b{_SENSITIVE_KEY_NAMES}\b\s*[:=]\s*)"
    r"(?!\[REDACTED\]|[\"'])([^\s\"'&;,\]\)\}]+)"
)

_BLOCKED_HOST_EXACT = frozenset(
    {"localhost", "local", "internal", "localdomain", "metadata", "metadata.goog"}
)
_BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa")

_PROTECTED_BRANCHES = frozenset({"main", "master"})
_SENSITIVE_RM_ROOTS = frozenset(
    {
        "/",
        "~",
        ".",
        "..",
        "*",
        "$home",
        "${home}",
        "/etc",
        "/usr",
        "/bin",
        "/sbin",
        "/lib",
        "/lib64",
        "/boot",
        "/dev",
        "/proc",
        "/sys",
        "/var",
        "/opt",
        "/root",
        "/home",
        "/users",
        "/system",
        "/applications",
        "/library",
    }
)
_RM_SEGMENT_RE = re.compile(
    r"(?:^|[;&|\n(`])\s*(?:(?:sudo|env|command|nohup)\s+)*(?:(?:/usr)?/bin/)?rm\s+([^;&|\n)`]+)"
)
_GIT_SEGMENT_RE = re.compile(
    r"(?:^|[;&|\n(`])\s*(?:(?:sudo|env|command)\s+)*"
    r"(?:(?:/usr(?:/local)?)?/bin/)?git\s+([^;&|\n)`]+)"
)
_PIPE_TO_SHELL_RE = re.compile(
    r"(?i)\b(?:curl|wget)\b[^|;\n]*\|\s*(?:(?:sudo|env|command)\s+)*"
    r"(?:(?:/usr)?/bin/)?"
    r"(?:sh|bash|zsh|dash|ksh|fish|ash|csh|tcsh|python[23]?|perl|ruby|node)\b"
)
_SUBST_TO_SHELL_RE = re.compile(
    r"(?i)\b(?:sh|bash|zsh|dash|eval|source)\b[^;\n]*(?:<\(|`|\$\()\s*(?:curl|wget)\b"
)
_MKFS_RE = re.compile(
    r"(?:^|[;&|\n(`]|\bxargs\s+|-exec\s+)\s*(?:(?:sudo|env|command)\s+)*"
    r"(?:/(?:usr/)?s?bin/)?mkfs(?:\.[A-Za-z0-9_+-]+)?(?=\s|$|[;|&)`])"
)
_DD_IF_RE = re.compile(
    r"(?:^|[;&|\n(`])\s*(?:(?:sudo|env|command)\s+)*(?:/(?:usr/)?bin/)?dd\b[^;&|\n)`]*\bif="
)
_ENV_DUMP_STAGE_RE = re.compile(
    r"^\s*(?:(?:sudo|env|command)\s+)*(?:(?:/usr)?/bin/)?"
    r"(?:env|printenv|export|set)\b(?:\s|$)"
)
_SENSITIVE_FILE_STAGE_RE = re.compile(
    r"(?i)(?:^|\s)(?:~?/|\$HOME/|/)?(?:\.env(?:\.[A-Za-z0-9_.-]+)?|"
    r"\.aws/(?:credentials|config)|\.ssh/id_[A-Za-z0-9_.-]+|\.netrc|\.npmrc|"
    r"\.pypirc|\.git-credentials|/etc/shadow)\b"
)
_NETWORK_CLIENT_RE = re.compile(
    r"(?:^|\s)(?:(?:sudo|env|command)\s+)*(?:(?:/usr(?:/local)?)?/bin/)?"
    r"(?:curl|wget|nc|ncat|netcat|socat|scp|rsync|ftp|telnet)\b"
)
_INLINE_EXFIL_RE = re.compile(
    r"(?i)\b(?:curl|wget|nc|ncat|netcat|socat)\b[^;&|\n]*"
    r"(?:\$\(\s*(?:env|printenv)\b|`\s*(?:env|printenv)\b|"
    r"(?:@|--post-file=|-T\s+|-F\s+[^\s]*@)(?:~?/|\$HOME/|/)?"
    r"(?:\.env(?:\.[A-Za-z0-9_.-]+)?|\.aws/(?:credentials|config)|"
    r"\.ssh/id_[A-Za-z0-9_.-]+|\.netrc|\.npmrc|\.pypirc|\.git-credentials|/etc/shadow))"
)


class PolicyViolation(Exception):
    """Raised when an operation violates sandbox, path, URL, or command policy."""

    def __init__(self, code: str, message: str, remediation: str = "") -> None:
        self.code = code
        self.message = message
        self.remediation = remediation
        detail = f"[{code}] {message}"
        if remediation:
            detail = f"{detail} Remediation: {remediation}"
        super().__init__(detail)


def _validate_mode(mode: str) -> None:
    if mode not in SANDBOX_MODES:
        raise PolicyViolation(
            code="INVALID_SANDBOX_MODE",
            message=f"Unsupported sandbox mode {mode!r}.",
            remediation=f"Select one of: {', '.join(SANDBOX_MODES)}.",
        )


def redact_secrets(text: str) -> str:
    """Redact API keys, private key blocks, bearer tokens, and secret assignments."""
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if not text:
        return text

    redacted = _PRIVATE_KEY_BLOCK_RE.sub(REDACTED, text)
    redacted = _PRIVATE_KEY_UNCLOSED_RE.sub(REDACTED, redacted)
    redacted = _AWS_KEY_RE.sub(REDACTED, redacted)
    redacted = _GITHUB_PAT_RE.sub(REDACTED, redacted)
    redacted = _OPENAI_ANTHROPIC_KEY_RE.sub(REDACTED, redacted)
    redacted = _GOOGLE_API_KEY_RE.sub(REDACTED, redacted)
    redacted = _BEARER_TOKEN_RE.sub(rf"\g<1>{REDACTED}", redacted)
    redacted = _KV_QUOTED_RE.sub(rf"\g<1>\g<2>{REDACTED}\g<2>", redacted)
    redacted = _KV_UNQUOTED_RE.sub(rf"\g<1>{REDACTED}", redacted)
    return redacted


def _escapes_via_relative_dotdot(raw_target: Path) -> bool:
    depth = 0
    for part in raw_target.parts:
        if part in ("", "."):
            continue
        if part == "..":
            depth -= 1
            if depth < 0:
                return True
        else:
            depth += 1
    return False


def validate_workspace_path(
    target_path: str | Path,
    workspace_root: str | Path,
    mode: str = DEFAULT_SANDBOX_MODE,
    write: bool = False,
) -> Path:
    """Resolve and validate that target_path stays within workspace_root for mode."""
    _validate_mode(mode)
    if write and mode == "read-only":
        raise PolicyViolation(
            code="READ_ONLY_MODE",
            message="Write operation blocked in 'read-only' sandbox mode.",
            remediation="Use 'workspace-write' or 'gated-network' mode for write operations.",
        )

    if not isinstance(target_path, (str, Path)) or not isinstance(workspace_root, (str, Path)):
        raise PolicyViolation(
            code="INVALID_PATH",
            message="Target path and workspace root must be str or Path instances.",
            remediation="Pass valid filesystem paths.",
        )

    target_str = str(target_path)
    root_str = str(workspace_root)
    if "\x00" in target_str or "\x00" in root_str or not target_str.strip() or not root_str.strip():
        raise PolicyViolation(
            code="INVALID_PATH",
            message="Paths must be non-empty and cannot contain null bytes.",
            remediation="Provide a valid path inside the workspace root.",
        )

    try:
        root_resolved = Path(workspace_root).resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise PolicyViolation(
            code="INVALID_WORKSPACE_ROOT",
            message=f"Could not resolve workspace root {workspace_root!r}: {exc}",
            remediation="Ensure workspace_root points to a valid directory.",
        ) from exc

    raw_target = Path(target_path)
    if not raw_target.is_absolute() and _escapes_via_relative_dotdot(raw_target):
        raise PolicyViolation(
            code="PATH_TRAVERSAL",
            message=f"Path {target_path!r} attempts traversal outside workspace root.",
            remediation="Use a path confined within workspace_root without leading '..'.",
        )

    candidate = raw_target if raw_target.is_absolute() else (root_resolved / raw_target)
    try:
        resolved_target = candidate.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise PolicyViolation(
            code="PATH_RESOLUTION_ERROR",
            message=f"Could not safely resolve path {target_path!r}: {exc}",
            remediation="Check for broken symlink loops or invalid path components.",
        ) from exc

    if not resolved_target.is_relative_to(root_resolved):
        raise PolicyViolation(
            code="PATH_OUTSIDE_WORKSPACE",
            message=(
                f"Resolved path {str(resolved_target)!r} escapes workspace root "
                f"{str(root_resolved)!r}."
            ),
            remediation="Keep all file operations and symlinks strictly within workspace_root.",
        )

    return resolved_target


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return True
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None and _is_blocked_ip(mapped):
        return True
    sixtofour = getattr(ip, "sixtofour", None)
    if sixtofour is not None and _is_blocked_ip(sixtofour):
        return True
    teredo = getattr(ip, "teredo", None)
    if teredo is not None and (_is_blocked_ip(teredo[0]) or _is_blocked_ip(teredo[1])):
        return True
    return False


def validate_url(url: str, mode: str = "gated-network") -> str:
    """Validate an outbound URL against sandbox mode and SSRF restrictions."""
    _validate_mode(mode)
    if mode != "gated-network":
        raise PolicyViolation(
            code="NETWORK_DISABLED",
            message=f"Outbound network access is disabled in {mode!r} sandbox mode.",
            remediation="Switch to 'gated-network' mode to allow validated HTTP(S) URLs.",
        )

    if not isinstance(url, str) or not url.strip():
        raise PolicyViolation(
            code="INVALID_URL",
            message="URL must be a non-empty string.",
            remediation="Provide a valid public http:// or https:// URL.",
        )

    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise PolicyViolation(
            code="INVALID_URL",
            message="URL contains whitespace or control characters.",
            remediation="Provide a clean, properly encoded URL without whitespace.",
        )

    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise PolicyViolation(
            code="DISALLOWED_URL_SCHEME",
            message=f"URL scheme {parsed.scheme!r} is not allowed.",
            remediation="Only http:// and https:// URLs are permitted.",
        )

    if parsed.username is not None or parsed.password is not None:
        raise PolicyViolation(
            code="URL_CREDENTIALS_FORBIDDEN",
            message="Embedded credentials in URLs are forbidden.",
            remediation="Remove userinfo from the URL and supply auth headers separately.",
        )

    try:
        _ = parsed.port
    except ValueError as exc:
        raise PolicyViolation(
            code="INVALID_URL",
            message=f"Malformed port in URL: {exc}",
            remediation="Use a valid TCP port number between 1 and 65535.",
        ) from exc

    raw_host = parsed.hostname
    if not raw_host:
        raise PolicyViolation(
            code="INVALID_URL",
            message="URL is missing a hostname.",
            remediation="Provide a valid public hostname or IP address.",
        )

    host = raw_host.rstrip(".").lower()
    if not host:
        raise PolicyViolation(
            code="INVALID_URL",
            message="URL hostname cannot be empty.",
            remediation="Provide a valid public hostname or IP address.",
        )

    if host in _BLOCKED_HOST_EXACT or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise PolicyViolation(
            code="BLOCKED_HOST",
            message=f"Access to internal or local hostname {host!r} is blocked.",
            remediation="Use a publicly routable hostname.",
        )

    host_no_zone = host.split("%", 1)[0]
    try:
        ip_obj = ipaddress.ip_address(host_no_zone)
    except ValueError:
        try:
            packed = socket.inet_aton(host_no_zone)
        except OSError:
            return url
        ipv4 = ipaddress.IPv4Address(packed)
        if str(ipv4) != host_no_zone or _is_blocked_ip(ipv4):
            raise PolicyViolation(
                code="BLOCKED_IP_ADDRESS",
                message=(
                    f"Access to private, loopback, link-local, or non-canonical IP "
                    f"{host!r} is blocked."
                ),
                remediation="Use a canonical, globally routable public IP or hostname.",
            ) from None
        return url

    if _is_blocked_ip(ip_obj):
        raise PolicyViolation(
            code="BLOCKED_IP_ADDRESS",
            message=f"Access to non-public IP address {str(ip_obj)!r} is blocked.",
            remediation="Use a globally routable public IP address.",
        )

    return url


def _safe_shlex_split(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _normalize_rm_target(arg: str) -> str:
    cleaned = arg.strip().strip("\"'")
    if cleaned != "/":
        cleaned = cleaned.rstrip("/") or "/"
    if cleaned.endswith("/*") and len(cleaned) > 2:
        cleaned = cleaned[:-2] or "/"
    elif cleaned == "/*":
        cleaned = "/"
    return cleaned


def _check_rm_commands(command: str) -> None:
    for match in _RM_SEGMENT_RE.finditer(command):
        tokens = _safe_shlex_split(match.group(1))
        recursive = False
        targets: list[str] = []
        end_of_flags = False
        for tok in tokens:
            if not end_of_flags and tok == "--":
                end_of_flags = True
                continue
            if not end_of_flags and tok.startswith("--"):
                if tok == "--recursive":
                    recursive = True
                continue
            if not end_of_flags and tok.startswith("-") and len(tok) > 1:
                if "r" in tok[1:] or "R" in tok[1:]:
                    recursive = True
                continue
            targets.append(tok)

        if not recursive:
            continue

        for target in targets:
            norm = _normalize_rm_target(target)
            if norm.lower() in _SENSITIVE_RM_ROOTS:
                raise PolicyViolation(
                    code="DESTRUCTIVE_RM",
                    message=f"Recursive deletion targeting {target!r} is blocked.",
                    remediation=(
                        "Scope rm to a specific project subdirectory or pass override_token."
                    ),
                )


def _check_git_force_push(command: str) -> None:
    git_opts_with_arg = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
    push_opts_with_arg = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}

    for match in _GIT_SEGMENT_RE.finditer(command):
        tokens = _safe_shlex_split(match.group(1))
        skip_next_git_opt = False
        idx = 0
        while idx < len(tokens):
            tok = tokens[idx]
            if skip_next_git_opt:
                skip_next_git_opt = False
                idx += 1
                continue
            if tok in git_opts_with_arg:
                skip_next_git_opt = True
                idx += 1
                continue
            if tok.startswith("-"):
                idx += 1
                continue
            break

        if idx >= len(tokens) or tokens[idx] != "push":
            continue

        push_tokens = tokens[idx + 1 :]
        has_force = False
        positionals: list[str] = []
        skip_next_push_opt = False
        end_of_flags = False

        for tok in push_tokens:
            if skip_next_push_opt:
                skip_next_push_opt = False
                continue
            if not end_of_flags and tok == "--":
                end_of_flags = True
                continue
            if not end_of_flags and tok in push_opts_with_arg:
                skip_next_push_opt = True
                continue
            if not end_of_flags and tok.startswith("-"):
                if tok in {"--force", "--force-with-lease"} or tok.startswith(
                    "--force-with-lease="
                ):
                    has_force = True
                elif not tok.startswith("--") and "f" in tok[1:]:
                    has_force = True
                continue
            positionals.append(tok)

        for refspec in positionals:
            forced_ref = refspec.startswith("+")
            clean_ref = refspec[1:] if forced_ref else refspec
            dst = clean_ref.split(":")[-1]
            if dst.startswith("refs/heads/"):
                dst = dst[len("refs/heads/") :]
            if (has_force or forced_ref) and dst in _PROTECTED_BRANCHES:
                raise PolicyViolation(
                    code="FORCE_PUSH_PROTECTED_BRANCH",
                    message=f"Force-pushing to protected branch {dst!r} is blocked.",
                    remediation="Push to a feature branch or pass an authorized override_token.",
                )


def _check_credential_exfiltration(command: str) -> None:
    if _INLINE_EXFIL_RE.search(command):
        raise PolicyViolation(
            code="CREDENTIAL_EXFILTRATION",
            message=(
                "Command attempts to send environment variables or credential files "
                "over the network."
            ),
            remediation=(
                "Do not transmit environment secrets or credential files to external endpoints."
            ),
        )

    for chunk in re.split(r"[;\n]|&&|\|\|", command):
        stages = [part.strip() for part in chunk.split("|") if part.strip()]
        if len(stages) < 2:
            continue
        has_secret_source = any(
            _ENV_DUMP_STAGE_RE.search(stage) or _SENSITIVE_FILE_STAGE_RE.search(stage)
            for stage in stages[:-1]
        )
        if not has_secret_source:
            continue
        for later in stages[1:]:
            if _NETWORK_CLIENT_RE.search(later):
                raise PolicyViolation(
                    code="CREDENTIAL_EXFILTRATION",
                    message=(
                        "Piping environment or credential contents into a network tool "
                        "is blocked."
                    ),
                    remediation=(
                        "Inspect variables locally without piping secrets to network clients."
                    ),
                )


_SHELL_BINARIES = frozenset({"sh", "bash", "zsh", "dash", "ksh", "ash", "fish"})


def _extract_shell_c_payloads(command: str) -> list[str]:
    payloads: list[str] = []
    tokens = _safe_shlex_split(command)
    for idx, tok in enumerate(tokens):
        base = Path(tok).name
        if base in _SHELL_BINARIES:
            for offset in range(1, min(4, len(tokens) - idx)):
                flag = tokens[idx + offset]
                if (
                    flag == "-c"
                    or (flag.startswith("-") and not flag.startswith("--") and flag.endswith("c"))
                ) and idx + offset + 1 < len(tokens):
                    payloads.append(tokens[idx + offset + 1])
                    break
        elif base == "eval" and idx + 1 < len(tokens):
            payloads.append(tokens[idx + 1])
    return payloads


def _check_command_text(command: str, _depth: int = 0) -> None:
    _check_rm_commands(command)

    if _PIPE_TO_SHELL_RE.search(command) or _SUBST_TO_SHELL_RE.search(command):
        raise PolicyViolation(
            code="REMOTE_SCRIPT_EXECUTION",
            message=(
                "Piping or substituting remote download output directly into a shell "
                "is blocked."
            ),
            remediation=(
                "Download and inspect the script before executing, or supply override_token."
            ),
        )

    _check_git_force_push(command)

    if _MKFS_RE.search(command):
        raise PolicyViolation(
            code="DISK_FORMAT_COMMAND",
            message="Filesystem formatting command (mkfs) is blocked.",
            remediation="Provide an explicit override_token if formatting a device is authorized.",
        )

    if _DD_IF_RE.search(command):
        raise PolicyViolation(
            code="RAW_DISK_COPY",
            message="Raw block/stream copy command (dd if=) is blocked.",
            remediation="Provide an explicit override_token if dd execution is authorized.",
        )

    _check_credential_exfiltration(command)

    if _depth < 3:
        for payload in _extract_shell_c_payloads(command):
            if payload.strip() and payload != command:
                _check_command_text(payload, _depth=_depth + 1)


def validate_command(command: str, override_token: str | None = None) -> None:
    """Validate a shell command against destructive and exfiltration policies."""
    if not isinstance(command, str) or not command.strip():
        raise PolicyViolation(
            code="INVALID_COMMAND",
            message="Command must be a non-empty string.",
            remediation="Provide a valid command string.",
        )

    if isinstance(override_token, str) and override_token.strip():
        return None

    _check_command_text(command)
    return None
