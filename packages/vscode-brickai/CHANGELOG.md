# Changelog

All notable changes to the **BrickAITools** VS Code & Cursor extension will be documented in this file.

## [4.0.0] - 2026-12-06

### Added
- **Web UI Control Plane (`brickai.openControlPlane`)**: Launches `brickai ui` in a dedicated integrated terminal and opens `http://127.0.0.1:8765/` in Simple Browser.
- **Studio Live Preview (`brickai.openPreview`)**: Auto-detects `dist`, `deck`, or `video` studio build directories, validates safe workspace paths, starts `brickai preview`, and opens the live preview URL.
- **Doctor Diagnostics (`brickai.runDoctor`)**: Runs `brickai doctor` in an integrated terminal for the active workspace.
- **Status Bar Shortcut**: Adds a left-aligned **BrickAI** status bar item for one-click access to the Web UI Control Plane.
- **Configuration Settings**: Exposes `brickai.executable`, `brickai.uiPort`, `brickai.previewPort`, and `brickai.previewDirectory`.
- **Marketplace Packaging**: Added `.vscodeignore`, `LICENSE`, `CHANGELOG.md`, and VS Code Marketplace metadata (`publisher`, `repository`, `license`, `categories`, `keywords`, `engines.vscode`).
