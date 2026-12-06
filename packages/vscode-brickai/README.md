# BrickAITools for VS Code & Cursor

Zero-dependency thin extension connecting VS Code and Cursor to the local **BrickAITools** CLI (`brickai ui`, `brickai preview`, `brickai doctor`, plus an embedded Studio Webview Preview panel).

![BrickAITools VS Code Extension Preview](media/preview.png)

## Prerequisites

- **BrickAITools CLI** (`brickai`) installed via `pip install brickai`, `pipx install brickai`, or `brew install brickai` (or configure `brickai.executable`).
- **VS Code 1.85+** or **Cursor**.

## Commands

| Command | ID | Action |
| --- | --- | --- |
| `BrickAITools: Open Web UI Control Plane` | `brickai.openControlPlane` | Starts `brickai ui` in a dedicated terminal and opens `http://127.0.0.1:8765/` in Simple Browser. |
| `BrickAITools: Open Studio Live Preview` | `brickai.openPreview` | Prompts for a built studio directory (`dist`, `deck`, or `video`), starts `brickai preview`, and opens `http://127.0.0.1:4173/` in Simple Browser. |
| `BrickAITools: Open Embedded Studio Webview` | `brickai.openWebviewPreview` | Opens an embedded VS Code Webview panel alongside the editor with a reload bar pointing at `brickai preview`. |
| `BrickAITools: Run Doctor Diagnostics` | `brickai.runDoctor` | Runs `brickai doctor` in an integrated terminal for the active workspace. |

## Status Bar

Adds a **BrickAI** status bar item on the left side that opens the Web UI Control Plane with one click.

## Configuration

- `brickai.executable` (default: `"brickai"`): CLI executable name or path.
- `brickai.uiPort` (default: `8765`): Port passed to `brickai ui`.
- `brickai.previewPort` (default: `4173`): Port passed to `brickai preview`.
- `brickai.previewDirectory` (default: `"dist"`): Default studio directory for `brickai preview`.

## Local Development

```sh
node --check packages/vscode-brickai/extension.js
```

To test locally in VS Code or Cursor, open `packages/vscode-brickai` and run **Debug: Start Debugging** (`F5`), or symlink the directory into your editor extensions folder.

## License

MIT
