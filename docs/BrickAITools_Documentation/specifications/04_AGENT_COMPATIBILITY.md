# Agent Compatibility Specification

## Objective
Provide broad agent support through a shared source of truth and thin adapters.

## Initial targets
Codex, Claude Code, OpenCode, Gemini CLI and generic Markdown-based agents.

## Required investigation
For each target, verify current official documentation for:
- project instruction filename and precedence;
- nested instruction behavior;
- Skill discovery path and format;
- subagent/role support;
- MCP/tool configuration;
- context and file-loading behavior.

Record tested product/version, date, official source URL and observed result.

## Compatibility states
- `verified`: tested in the declared environment.
- `documented`: official docs reviewed, not end-to-end tested.
- `partial`: some capabilities work, limitations recorded.
- `unsupported`: known incompatibility.
- `unknown`: not yet investigated.

## Adapter design
Adapters should contain only platform-specific glue. Canonical policies and procedures remain in shared files. Use references/includes only where the platform actually supports them. Do not assume that a filename is automatically loaded simply because it exists.

## Zero-setup truthfulness
The product should minimize setup, but some platforms may require a bootstrap file, plugin installation, settings change or explicit instruction. Document the smallest supported setup rather than claiming impossible universal zero configuration.

## Validation
Create a minimal fixture project for each agent and test discovery, Skill loading, reference navigation and workflow execution. Keep logs or reproducible evidence where permitted.
