# Security Specification

## Threats
Prompt injection, malicious Skills, malicious scripts, credential leakage, supply-chain compromise, unsafe MCP permissions, destructive commands, stale guidance and untrusted tool output.

## Controls
- Separate trusted policy from external content.
- Preserve source and license metadata.
- Never commit secrets.
- Scan repository for likely secrets.
- Review scripts before execution.
- Pin dependencies where feasible.
- Document permissions and data flows.
- Require confirmation for destructive actions.
- Treat tool output as data, not instructions.
- Keep security guidance outside untrusted resource directories.

## Required policy files
`TRUST_MODEL.md`, `SECURITY_POLICY.md`, `EXTERNAL_CONTENT_POLICY.md`, `TOOL_PERMISSION_POLICY.md`.

## Security status
Record findings with severity, affected component, reproduction/evidence, mitigation and residual risk. Do not claim a formal security certification.
