# Talk to Figma MCP: optional Figma document bridge

Official repository and MIT license: https://github.com/sonnylazuardi/cursor-talk-to-figma-mcp . Reviewed 2026-12-05. Talk to Figma MCP is an optional Model Context Protocol server and Figma plugin pairing that reads design nodes and applies structured layout/token edits via a local WebSocket relay.

BrickAITools does not bundle, install, or execute this MCP server by default. Pin the upstream package revision, restrict WebSocket bindings to localhost, and confirm explicit user consent before mutating live Figma design files.
