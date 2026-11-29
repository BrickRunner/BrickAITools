#!/usr/bin/env python3
"""Reproduce a local-only Playwright MCP handshake and button scenario."""
import argparse
import http.server
import json
import select
import subprocess
import tempfile
import threading
import time
from pathlib import Path


def run(package_root):
    package_root = Path(package_root).resolve()
    package = json.loads((package_root / "package.json").read_text())
    if package.get("name") != "@playwright/mcp" or package.get("version") != "0.0.86":
        raise ValueError("unexpected package/version")
    with tempfile.TemporaryDirectory() as temp:
        (Path(temp) / "index.html").write_text(
            '<title>BrickAITools pilot</title><h1>Local MCP test</h1>'
            '<button id="b" onclick="this.textContent=\'Clicked\'">Click me</button>')

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=temp, **kwargs)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        process = subprocess.Popen(["node", str(package_root / "cli.js"), "--headless", "--isolated"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, bufsize=1, cwd=temp)

        def call(method, params, ident):
            process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": ident,
                                            "method": method, "params": params}) + "\n")
            process.stdin.flush()
            end = time.monotonic() + 20
            while time.monotonic() < end:
                ready, _, _ = select.select([process.stdout], [], [], max(.1, end-time.monotonic()))
                if ready:
                    line = process.stdout.readline()
                    if not line:
                        break
                    response = json.loads(line)
                    if response.get("id") == ident:
                        return response
            raise TimeoutError(method)

        try:
            initialized = call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                              "clientInfo": {"name": "brickaitools-pilot", "version": "1"}}, 1)
            process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            process.stdin.flush()
            tools = call("tools/list", {}, 2)
            url = f"http://127.0.0.1:{server.server_port}/index.html"
            call("tools/call", {"name": "browser_navigate", "arguments": {"url": url}}, 3)
            before = call("tools/call", {"name": "browser_snapshot", "arguments": {}}, 4)
            call("tools/call", {"name": "browser_click", "arguments": {"target": "#b", "element": "local test button"}}, 5)
            after = call("tools/call", {"name": "browser_snapshot", "arguments": {}}, 6)
            before_text = json.dumps(before)
            after_text = json.dumps(after)
            return {"package_version": package["version"],
                    "protocol_version": initialized.get("result", {}).get("protocolVersion"),
                    "tool_count": len(tools.get("result", {}).get("tools", [])),
                    "heading_visible": "Local MCP test" in before_text,
                    "click_observed": "Clicked" in after_text,
                    "passed": "Local MCP test" in before_text and "Clicked" in after_text}
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            server.shutdown()
            server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.package_root)
    data = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(data)
    print(data, end="")


if __name__ == "__main__":
    main()
