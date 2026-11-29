# Playwright MCP optional pilot

The official `@playwright/mcp` server can automate a browser in an MCP client. `core/integrations/playwright_mcp.py` emits a pinned, local stdio configuration only when the package is already installed and verified. It does not download, execute, or register unknown code automatically. Browser navigation can transmit data to visited sites; keep profiles separate and use only permitted test sites. If the server is absent, continue with normal local tools.

Source: https://github.com/microsoft/playwright-mcp . Reviewed 2026-11-28. Apache-2.0, Node >=20, local browser; no mandatory paid API. Browser download, disk, memory and network access have operational costs. Actual agent compatibility needs a client-specific pilot.
