# Blender MCP: optional Blender 3D scene bridge

Official repository and MIT license: https://github.com/ahujasid/blender-mcp . Reviewed 2026-12-05. Blender MCP is an optional Model Context Protocol server and Blender addon that lets coding agents inspect, modify, and render local Blender 3D scenes over a local socket.

BrickAITools does not bundle, install, or execute this MCP server by default. Pin the upstream repository revision, run Blender and the MCP server strictly on localhost, and review generated Python/bpy commands before executing scene mutations.
