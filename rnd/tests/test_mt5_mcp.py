#!/usr/bin/env python3
"""Offline checks for rnd/tools/mt5_mcp.py against a fake MCP server."""
import http.server
import json
import os
import pathlib
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import mt5_mcp

TOKEN = "fake-test-token"
calls = []


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = req["method"]
        calls.append(method)
        if self.headers.get("Authorization") != "Bearer " + TOKEN:
            return self.reply(401, b"")
        if method == "initialize":
            return self.reply(200, self.result(req, {"serverInfo": {"name": "fake"}}), sid="S1")
        if self.headers.get("Mcp-Session-Id") != "S1":
            return self.reply(400, b"")
        if "id" not in req:
            return self.reply(202, b"")
        if req["params"]["name"] == "bad":
            return self.reply(200, json.dumps({"jsonrpc": "2.0", "id": req["id"], "error": {
                "code": -32600, "message": "boom"}}).encode())
        body = self.result(req, {"content": [{"type": "text", "text": req["params"]["name"]}]})
        if req["params"]["name"] == "sse":
            body = b"event: message\ndata: " + body + b"\n\n"
            return self.reply(200, body, "text/event-stream")
        self.reply(200, body)

    @staticmethod
    def result(req, result):
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

    def reply(self, code, body, ctype="application/json", sid=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if sid:
            self.send_header("Mcp-Session-Id", sid)
        self.end_headers()
        self.wfile.write(body)


def fails(fn, needle):
    try:
        fn()
    except mt5_mcp.MCPError as e:
        assert needle in str(e), e
        assert TOKEN not in str(e), "token leaked"
    else:
        raise AssertionError("expected MCPError: " + needle)


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/mcp"

    c = mt5_mcp.Client(url=url, token=TOKEN)
    c.init()
    assert calls == ["initialize", "notifications/initialized"], calls
    for name in ("plain", "sse"):
        assert c.tool(name, {})["result"]["content"][0]["text"] == name
    fails(lambda: c.tool("bad"), "boom")

    # Live-account safety: order tools never reach the server.
    before = len(calls)
    fails(lambda: c.tool("trade_send_market_order"), "research only")
    assert len(calls) == before

    fails(mt5_mcp.Client(url=url, token="wrong").init, "401")

    # Token lookup: environment first, then the private file.
    with tempfile.TemporaryDirectory() as td:
        f = pathlib.Path(td) / "token"
        f.write_text("from-file\n")
        os.environ["MT5_MCP_TOKEN"] = "from-env"
        assert mt5_mcp.load_token(f) == "from-env"
        del os.environ["MT5_MCP_TOKEN"]
        assert mt5_mcp.load_token(f) == "from-file"
        fails(lambda: mt5_mcp.load_token(f.with_name("missing")), "MT5_MCP_TOKEN")

    srv.shutdown()
    print("mt5_mcp check: PASS")


if __name__ == "__main__":
    main()
