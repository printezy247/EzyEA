#!/usr/bin/env python3
"""Minimal client for the MCP server built into MetaTrader 5 (stdlib only).

    c = Client()
    c.init()
    c.tool("get_terminal_info")

The token comes from MT5_MCP_TOKEN, else ~/.config/ezyea/mt5_mcp_token.
Order tools (trade_send_*, trade_modify_*, ...) are refused: research only.
"""
import json
import os
import pathlib
import urllib.error
import urllib.request

URL = "http://127.0.0.1:22346/mcp"
TOKEN_FILE = pathlib.Path.home() / ".config/ezyea/mt5_mcp_token"
PROTOCOL = "2025-06-18"
# The trade_* tools that only calculate or validate.
SAFE_TRADE_PREFIXES = ("trade_check_", "trade_order_calc_")


class MCPError(RuntimeError):
    pass


def load_token(path=TOKEN_FILE):
    token = os.environ.get("MT5_MCP_TOKEN", "").strip()
    if token:
        return token
    try:
        return pathlib.Path(path).read_text(encoding="utf-8").strip()
    except OSError as e:
        raise MCPError(f"no token: set MT5_MCP_TOKEN or create {path}") from e


class Client:
    def __init__(self, url=URL, token=None, timeout=360):
        # timeout exceeds the 300 s a waiting tester_run_backtest may take
        self.url, self.timeout = url, timeout
        self._token = token or load_token()
        self._session = None
        self._id = 0

    def init(self):
        res = self._send("initialize", {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "ezyea-rnd", "version": "1"}})
        self._send("notifications/initialized", notify=True)
        return res

    def tool(self, name, arguments=None):
        """Call one tool and return the full JSON-RPC response."""
        if name.startswith("trade_") and not name.startswith(SAFE_TRADE_PREFIXES):
            raise MCPError(f"{name} refused: research only, no live orders")
        return self._send("tools/call", {"name": name, "arguments": arguments or {}})

    def _send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self._id += 1
            msg["id"] = self._id
        headers = {
            "Authorization": "Bearer " + self._token,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL,
        }
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        req = urllib.request.Request(self.url, json.dumps(msg).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                self._session = r.headers.get("Mcp-Session-Id") or self._session
                body = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raise MCPError(f"{method}: HTTP {e.code}") from e
        except OSError as e:
            raise MCPError(f"{method}: cannot reach {self.url} (is MT5 open?): {e}") from e
        if notify:
            return None
        for obj in self._messages(body):
            if obj.get("id") == msg["id"]:
                if "error" in obj:
                    raise MCPError(f"{method}: {obj['error'].get('message')}")
                return obj
        raise MCPError(f"{method}: no response in server reply")

    @staticmethod
    def _messages(body):
        """Yield JSON objects from a plain JSON or event-stream body."""
        if body.lstrip().startswith("{"):
            yield json.loads(body)
            return
        for line in body.splitlines():
            if line.startswith("data:") and line[5:].strip():
                yield json.loads(line[5:])
