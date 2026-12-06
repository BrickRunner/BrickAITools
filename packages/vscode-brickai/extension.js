"use strict";

const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

const DEFAULT_UI_PORT = 8765;
const DEFAULT_PREVIEW_PORT = 4173;
const DEFAULT_PREVIEW_DIR = "dist";
const SAFE_EXECUTABLE_RE = /^[A-Za-z0-9_./\\:-]+$/;
const SAFE_REL_PATH_RE = /^[A-Za-z0-9_./\\ -]+$/;

const terminals = new Map();

function getWorkspaceRoot() {
  const folders = vscode.workspace.workspaceFolders;
  if (folders && folders.length > 0) {
    return folders[0].uri.fsPath;
  }
  return undefined;
}

function getConfig() {
  return vscode.workspace.getConfiguration("brickai");
}

function sanitizePort(value, fallback) {
  const num = Number(value);
  if (Number.isInteger(num) && num >= 1 && num <= 65535) {
    return num;
  }
  return fallback;
}

function quoteShellArg(value) {
  const str = String(value);
  if (process.platform === "win32") {
    return `"${str.replace(/"/g, '\\"')}"`;
  }
  return `'${str.replace(/'/g, `'\\''`)}'`;
}

function getExecutable() {
  const raw = String(getConfig().get("executable", "brickai") || "brickai").trim();
  if (!raw || !SAFE_EXECUTABLE_RE.test(raw)) {
    vscode.window.showWarningMessage(
      "BrickAITools: Invalid brickai.executable setting; falling back to 'brickai'."
    );
    return "brickai";
  }
  return quoteShellArg(raw);
}

function getOrCreateTerminal(name, cwd) {
  const existing = terminals.get(name);
  if (existing && existing.exitStatus === undefined) {
    return existing;
  }
  const options = cwd ? { name, cwd } : { name };
  const created = vscode.window.createTerminal(options);
  terminals.set(name, created);
  return created;
}

function detectPreviewDirectory(cwd, fallback) {
  if (cwd) {
    const candidates = [fallback, "dist", "deck", "video"];
    for (const candidate of candidates) {
      if (!candidate) {
        continue;
      }
      const fullPath = path.join(cwd, candidate);
      if (fs.existsSync(fullPath) && fs.statSync(fullPath).isDirectory()) {
        return candidate;
      }
    }
  }
  return fallback || DEFAULT_PREVIEW_DIR;
}

async function openUrlInIde(url) {
  try {
    await vscode.commands.executeCommand("simpleBrowser.show", url);
  } catch (_err) {
    await vscode.env.openExternal(vscode.Uri.parse(url));
  }
}

async function openControlPlane() {
  const cwd = getWorkspaceRoot();
  const port = sanitizePort(getConfig().get("uiPort", DEFAULT_UI_PORT), DEFAULT_UI_PORT);
  const exe = getExecutable();
  const rootArg = cwd ? ` --root ${quoteShellArg(cwd)}` : "";
  const cmd = `${exe} ui --host 127.0.0.1 --port ${port} --no-open${rootArg}`;

  const term = getOrCreateTerminal("BrickAI Control Plane", cwd);
  term.show(true);
  term.sendText(cmd, true);

  const url = `http://127.0.0.1:${port}/`;
  setTimeout(() => {
    void openUrlInIde(url);
  }, 800);
}

async function openPreview() {
  const cwd = getWorkspaceRoot();
  const config = getConfig();
  const port = sanitizePort(config.get("previewPort", DEFAULT_PREVIEW_PORT), DEFAULT_PREVIEW_PORT);
  const configuredDir = String(config.get("previewDirectory", DEFAULT_PREVIEW_DIR) || DEFAULT_PREVIEW_DIR).trim();
  const suggestedDir = detectPreviewDirectory(cwd, configuredDir);

  const dirInput = await vscode.window.showInputBox({
    title: "BrickAITools: Open Studio Live Preview",
    prompt: "Enter built studio directory to serve with hot-reload",
    value: suggestedDir,
    validateInput: (val) => {
      const trimmed = val.trim();
      if (!trimmed) {
        return "Directory path cannot be empty.";
      }
      if (!SAFE_REL_PATH_RE.test(trimmed) || trimmed.includes("..")) {
        return "Use a safe relative directory path inside the workspace.";
      }
      return undefined;
    },
  });

  if (dirInput === undefined) {
    return;
  }

  const targetDir = dirInput.trim();
  const exe = getExecutable();
  const rootArg = cwd ? ` --root ${quoteShellArg(cwd)}` : "";
  const cmd = `${exe} preview ${quoteShellArg(targetDir)} --host 127.0.0.1 --port ${port} --no-open${rootArg}`;

  const term = getOrCreateTerminal("BrickAI Preview", cwd);
  term.show(true);
  term.sendText(cmd, true);

  const url = `http://127.0.0.1:${port}/`;
  setTimeout(() => {
    void openUrlInIde(url);
  }, 800);
}

async function openWebviewPreview() {
  const cwd = getWorkspaceRoot();
  const config = getConfig();
  const port = sanitizePort(config.get("previewPort", DEFAULT_PREVIEW_PORT), DEFAULT_PREVIEW_PORT);
  const configuredDir = String(config.get("previewDirectory", DEFAULT_PREVIEW_DIR) || DEFAULT_PREVIEW_DIR).trim();
  const targetDir = detectPreviewDirectory(cwd, configuredDir);
  const exe = getExecutable();
  const rootArg = cwd ? ` --root ${quoteShellArg(cwd)}` : "";
  const cmd = `${exe} preview ${quoteShellArg(targetDir)} --host 127.0.0.1 --port ${port} --no-open${rootArg}`;

  const term = getOrCreateTerminal("BrickAI Preview", cwd);
  term.sendText(cmd, true);

  const previewUrl = `http://127.0.0.1:${port}/`;
  const panel = vscode.window.createWebviewPanel(
    "brickaiStudioPreview",
    `BrickAI Preview (${targetDir})`,
    vscode.ViewColumn.Beside,
    {
      enableScripts: true,
      retainContextWhenHidden: true,
    }
  );

  panel.webview.html = [
    "<!DOCTYPE html>",
    '<html lang="en"><head><meta charset="UTF-8">',
    `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src http://127.0.0.1:${port} http://localhost:${port}; style-src 'unsafe-inline'; script-src 'unsafe-inline';">`,
    "<style>",
    "html, body { margin:0; padding:0; width:100%; height:100%; background:#09090b; color:#f4f4f5; font-family:-apple-system,BlinkMacSystemFont,sans-serif; overflow:hidden; }",
    ".bar { display:flex; align-items:center; justify-content:space-between; padding:8px 14px; border-bottom:1px solid #27272a; background:#18181b; font-size:12px; }",
    ".badge { color:#10b981; font-family:monospace; }",
    "button { background:#27272a; color:#f4f4f5; border:1px solid #3f3f46; border-radius:4px; padding:4px 10px; cursor:pointer; font-size:12px; }",
    "button:hover { border-color:#10b981; }",
    "iframe { width:100%; height:calc(100vh - 41px); border:none; background:#09090b; }",
    "</style></head><body>",
    `<div class="bar"><span>BrickAITools Studio Preview &middot; <span class="badge">${previewUrl}</span></span><button onclick="document.getElementById('f').src='${previewUrl}?t='+Date.now()">Reload</button></div>`,
    `<iframe id="f" src="${previewUrl}"></iframe>`,
    "</body></html>",
  ].join("\n");
}

async function runDoctor() {
  const cwd = getWorkspaceRoot();
  const exe = getExecutable();
  const rootArg = cwd ? ` --root ${quoteShellArg(cwd)}` : "";
  const cmd = `${exe} doctor${rootArg}`;

  const term = getOrCreateTerminal("BrickAI Doctor", cwd);
  term.show(true);
  term.sendText(cmd, true);
}

function activate(context) {
  const statusBarItem = vscode.window.createStatusBarItem(
    vscode.StatusBarAlignment.Left,
    100
  );
  statusBarItem.text = "$(dashboard) BrickAI";
  statusBarItem.tooltip = "BrickAITools: Open Web UI Control Plane";
  statusBarItem.command = "brickai.openControlPlane";
  statusBarItem.show();

  const terminalCleanup = vscode.window.onDidCloseTerminal((closed) => {
    for (const [name, term] of terminals.entries()) {
      if (term === closed) {
        terminals.delete(name);
      }
    }
  });

  context.subscriptions.push(
    statusBarItem,
    terminalCleanup,
    vscode.commands.registerCommand("brickai.openControlPlane", openControlPlane),
    vscode.commands.registerCommand("brickai.openPreview", openPreview),
    vscode.commands.registerCommand("brickai.openWebviewPreview", openWebviewPreview),
    vscode.commands.registerCommand("brickai.runDoctor", runDoctor)
  );
}

function deactivate() {
  terminals.clear();
}

module.exports = {
  activate,
  deactivate,
};
