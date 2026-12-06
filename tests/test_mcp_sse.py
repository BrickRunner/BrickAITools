"""Tests for HTTP/SSE transport in brickai.mcp_server."""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

from brickai.mcp_server import MAX_HTTP_BODY_BYTES, TOOLS, create_mcp_http_server, serve_sse


def _post_raw(
    host: str,
    port: int,
    path: str,
    body: bytes,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        conn.request("POST", path, body=body, headers=req_headers)
        resp = conn.getresponse()
        resp_body = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, resp_body
    finally:
        conn.close()


def _get_raw(
    host: str,
    port: int,
    path: str,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        resp_body = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, resp_body
    finally:
        conn.close()


def _read_sse_event(fp: http.client.HTTPResponse) -> tuple[str | None, str | None]:
    event_name: str | None = None
    data_lines: list[str] = []
    while True:
        raw_line = fp.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
        if line == "":
            if event_name is not None or data_lines:
                return event_name, "\n".join(data_lines)
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    return event_name, "\n".join(data_lines) if data_lines else None


def test_mcp_http_sse_endpoints_and_jsonrpc_lifecycle(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")

    server = create_mcp_http_server(host="127.0.0.1", port=0, root=tmp_path)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # 1. GET /health
        status, headers, raw_body = _get_raw("127.0.0.1", port, "/health")
        assert status == 200
        assert "application/json" in headers.get("content-type", "")
        health = json.loads(raw_body.decode("utf-8"))
        assert health == {"status": "ok", "transport": "sse", "tools": 14}
        assert len(TOOLS) == 14

        # 2. GET /sse?once=1 non-blocking handshake check
        once_status, once_headers, once_body = _get_raw("127.0.0.1", port, "/sse?once=1")
        assert once_status == 200
        assert once_headers.get("content-type") == "text/event-stream"
        assert once_headers.get("cache-control") == "no-cache"
        assert once_headers.get("connection") == "keep-alive"
        once_text = once_body.decode("utf-8")
        assert "event: endpoint\n" in once_text
        assert "data: /messages?sessionId=" in once_text

        # 2b. Plain GET /sse without Accept header still returns SSE endpoint event
        plain_sse_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            plain_sse_conn.request("GET", "/sse")
            plain_sse_resp = plain_sse_conn.getresponse()
            assert plain_sse_resp.status == 200
            assert plain_sse_resp.getheader("Content-Type") == "text/event-stream"
            plain_ev, plain_data = _read_sse_event(plain_sse_resp)
            assert plain_ev == "endpoint"
            assert plain_data is not None and plain_data.startswith("/messages?sessionId=")
        finally:
            plain_sse_conn.close()

        # 3. Streaming GET /sse keeps stream open and relays session responses
        sse_conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            sse_conn.request("GET", "/sse", headers={"Accept": "text/event-stream"})
            sse_resp = sse_conn.getresponse()
            assert sse_resp.status == 200
            assert sse_resp.getheader("Content-Type") == "text/event-stream"
            assert sse_resp.getheader("Cache-Control") == "no-cache"
            assert sse_resp.getheader("Connection") == "keep-alive"

            ev_name, ev_data = _read_sse_event(sse_resp)
            assert ev_name == "endpoint"
            assert ev_data is not None and ev_data.startswith("/messages?sessionId=")

            # 4. POST /messages?sessionId=... initialize
            init_status, _, init_body = _post_raw(
                "127.0.0.1",
                port,
                ev_data,
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "sse-test"}},
                    }
                ).encode("utf-8"),
            )
            assert init_status == 200
            init_payload = json.loads(init_body.decode("utf-8"))
            assert init_payload["id"] == 1
            assert init_payload["result"]["protocolVersion"] == "2024-11-05"
            assert init_payload["result"]["serverInfo"]["name"] == "brickai"

            sse_msg_ev, sse_msg_data = _read_sse_event(sse_resp)
            assert sse_msg_ev == "message"
            assert sse_msg_data is not None
            assert json.loads(sse_msg_data)["id"] == 1
        finally:
            sse_conn.close()

        # 5. Notification returns 202 accepted
        notif_status, _, notif_body = _post_raw(
            "127.0.0.1",
            port,
            "/messages",
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8"),
        )
        assert notif_status == 202
        assert json.loads(notif_body.decode("utf-8")) == {"status": "accepted"}

        # 6. POST /messages tools/list returns 14 tools
        list_status, _, list_body = _post_raw(
            "127.0.0.1",
            port,
            "/messages",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).encode("utf-8"),
        )
        assert list_status == 200
        list_payload = json.loads(list_body.decode("utf-8"))
        assert len(list_payload["result"]["tools"]) == 14

        # 7. POST /messages tools/call (brickai_detect_stack & brickai_audit_security)
        call_status, _, call_body = _post_raw(
            "127.0.0.1",
            port,
            "/messages",
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "brickai_detect_stack", "arguments": {}},
                }
            ).encode("utf-8"),
        )
        assert call_status == 200
        call_payload = json.loads(call_body.decode("utf-8"))
        assert call_payload["id"] == 3
        assert call_payload["result"]["isError"] is False
        stack_data = json.loads(call_payload["result"]["content"][0]["text"])
        assert stack_data["ok"] is True
        assert "python" in stack_data["languages"]

        # POST /mcp alias also works
        mcp_status, _, mcp_body = _post_raw(
            "127.0.0.1",
            port,
            "/mcp",
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "brickai_audit_security", "arguments": {"path": "."}},
                }
            ).encode("utf-8"),
        )
        assert mcp_status == 200
        mcp_payload = json.loads(mcp_body.decode("utf-8"))
        assert mcp_payload["id"] == 4
        audit_data = json.loads(mcp_payload["result"]["content"][0]["text"])
        assert audit_data["ok"] is True

        # 8. Invalid JSON returns -32700 parse error
        bad_status, _, bad_body = _post_raw(
            "127.0.0.1",
            port,
            "/messages",
            b"{not-valid-json",
        )
        assert bad_status == 400
        bad_payload = json.loads(bad_body.decode("utf-8"))
        assert bad_payload["jsonrpc"] == "2.0"
        assert bad_payload["id"] is None
        assert bad_payload["error"]["code"] == -32700

        # 9. Oversized body (> 1MB) is rejected with 413
        big_status, _, big_body = _post_raw(
            "127.0.0.1",
            port,
            "/messages",
            b"x" * (MAX_HTTP_BODY_BYTES + 1),
        )
        assert big_status == 413
        big_payload = json.loads(big_body.decode("utf-8"))
        assert big_payload["error"]["code"] == -32600

        # 10. CORS allows localhost origins only
        _, local_headers, _ = _get_raw(
            "127.0.0.1",
            port,
            "/health",
            headers={"Origin": "http://localhost:3000"},
        )
        assert local_headers.get("access-control-allow-origin") == "http://localhost:3000"

        _, remote_headers, _ = _get_raw(
            "127.0.0.1",
            port,
            "/health",
            headers={"Origin": "https://evil.example.com"},
        )
        assert "access-control-allow-origin" not in remote_headers
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_serve_sse_validation_and_clean_lifecycle(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="host"):
        create_mcp_http_server(host="", port=0, root=tmp_path)
    with pytest.raises(ValueError, match="port"):
        create_mcp_http_server(host="127.0.0.1", port=70000, root=tmp_path)
    with pytest.raises(ValueError, match="existing directory"):
        create_mcp_http_server(host="127.0.0.1", port=0, root=tmp_path / "missing")

    with patch("brickai.mcp_server._McpHTTPServer.serve_forever", side_effect=KeyboardInterrupt):
        rc = serve_sse(host="127.0.0.1", port=0, root=tmp_path)
    assert rc == 0
