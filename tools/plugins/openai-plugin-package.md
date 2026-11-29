# OpenAI plugin package

Category: optional plugin packaging for ChatGPT and Codex. Official source: https://developers.openai.com/plugins/concepts/plugins (reviewed 2026-11-28). The official architecture describes Skills, an optional MCP server, and optional UI resources. A Skills-only package can add workflows without a live service; an MCP server adds controlled actions and data access.

Prerequisites: a plugin manifest and resources following the current publisher documentation, plus an eligible client and installation route. Authentication is unnecessary for local Skill text but may be required by an MCP-backed service. Permissions depend on bundled tools and hooks; inspect read, write, network, and command execution separately. Do not publish or install a package merely because it appears in this catalog.

Example design: package one narrowly described Skill for a repeated workflow, validate its references, and add an MCP server only if the workflow needs live data or actions. Security risks include untrusted package instructions, powerful server scopes, and hooks that execute commands. Alternative: use this repository's local `.agents/skills/` directory without plugin packaging. License depends on the specific plugin. Maintenance status: documented as a packaging option; BrickAITools is not currently shipped as an OpenAI plugin.
