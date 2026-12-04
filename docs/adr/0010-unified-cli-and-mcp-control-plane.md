# ADR-0010: Unified CLI and MCP Control Plane

- **Status:** Accepted
- **Date:** 2026-12-04
- **Version:** v2.0.0

## Context

BrickAITools v1 relied on scattered scripts, loose python execution wrappers, and separate ad-hoc entry points for agent invocation, which caused inconsistent argument parsing, fragmented tool execution traces, and brittle integrations with external Model Context Protocol (MCP) clients.

## Decision

Consolidate loose scripts into a unified `brickai` CLI (`brickai/cli.py`) and a native 12-tool stdio MCP server (`brickai/mcp_server.py`) featuring a zero-dependency JSON-RPC 2.0 fallback. All core commands (`scan`, `run`, `audit`, `mcp`, `memory`) will be accessible through standard command-line flags as well as structured MCP tool calls over standard input/output.

## Consequences

- **Positive:** Provides a single, clean entry point for both human operators and LLM agents, ensuring consistent error handling, structured logging, and robust MCP tool discovery.
- **Negative / Trade-offs:** Requires maintaining strict API stability across both CLI flags and MCP tool schemas.
- **Verification:** Automated integration test suite validating CLI argument parsing across all subcommands and verifying JSON-RPC 2.0 handshake and 12-tool invocation over stdio.
