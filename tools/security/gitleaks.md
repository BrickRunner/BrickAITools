# Gitleaks: local secret detection

Optional CLI. Official repository and MIT license: https://github.com/gitleaks/gitleaks . Install a pinned release from the official repository after reviewing the binary and its checksum. BrickAITools never downloads or installs it automatically.

`core/security_audit.py` runs `gitleaks dir` for current files, or `gitleaks git` only with `--history`. It uses `--redact=100` and a temporary JSON report; the BrickAITools summary discards `Secret` and `Match`. A finding means a suspected credential must be investigated and, if real, revoked/rotated. A clean scan cannot prove no secret exists; generated, ignored, encrypted, or unscanned files may remain. No API key, account, card, or network is required for local scanning. CPU and local temporary storage are the operational costs.
