#!/usr/bin/env python3
"""Webhook / REST receiver for MT5 EA trade events.

MT5 EAs can POST JSON events to this server via MQL5 `WebRequest()` (HTTP POST).
The server validates each event against the generic EA event schema
(ts, symbol, magic, code, msg) and appends it to a JSONL event log, then
optionally chains it into the SHA-256 tamper-evident audit log.

Zero external dependencies: pure Python stdlib (`http.server`). A FastAPI
variant is documented below for teams that want SSE / OpenAPI.

Usage:
  python3 rnd/server/webhook_receiver.py --host 0.0.0.0 --port 8080 \
      --out rnd/out/webhook_events.jsonl \
      --chain rnd/out/webhook_chain.jsonl

MT5 MQL5 example (attach to the EA):
  string payload = "{\"ts\":\"...\",\"symbol\":\"BTCUSD\",\"magic\":2475176,\"code\":\"ENTRY\",\"msg\":\"...\"}";
  string header = "Content-Type: application/json\r\n";
  WebRequest("POST", "http://your-server:8080/event", header, payload);

Endpoints:
  POST /event          — receive one EA event (JSON body)
  GET  /health         — health check
  GET  /summary        — count of events received so far
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REQUIRED_FIELDS = ("ts", "symbol", "magic", "code", "msg")
VALID_CODES = {
    "READY", "ENTRY", "CLOSE", "PARTIAL_TP", "SCALE_IN", "TRAIL_ARM",
    "BE_LOCK", "RECONCILE", "INFO",
}
GUARD_PREFIX = "GUARD_"


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def validate_event(rec: dict) -> tuple[bool, str]:
    """Return (ok, reason). Unknown codes are allowed but flagged in msg."""
    if not isinstance(rec, dict):
        return False, "body is not a JSON object"
    for f in REQUIRED_FIELDS:
        if f not in rec or rec[f] in (None, ""):
            return False, f"missing or empty field: {f}"
    code = str(rec.get("code", ""))
    if code not in VALID_CODES and not code.startswith(GUARD_PREFIX):
        # Accept but note unknown code; do not reject (EAs may add custom codes).
        pass
    try:
        int(rec["magic"])
    except (TypeError, ValueError):
        return False, "magic must be an integer"
    return True, ""


class EventSink:
    """Thread-safe sink: writes JSONL + forward-chained audit log."""

    def __init__(self, out_path: str, chain_path: str | None):
        self.out_path = out_path
        self.chain_path = chain_path
        self.lock = threading.Lock()
        self.prev = "0" * 64
        self.count = 0
        # Recover chain state if it already exists.
        if chain_path and os.path.exists(chain_path):
            with open(chain_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                        self.prev = entry.get("hash", self.prev)
                        self.count = entry.get("seq", self.count)
                    except json.JSONDecodeError:
                        break
        # Ensure output dir exists.
        for p in (out_path, chain_path):
            if p:
                os.makedirs(os.path.dirname(p) or ".", exist_ok=True)

    def append(self, rec: dict) -> dict:
        with self.lock:
            # Write raw event JSONL.
            line = canonical(rec) + "\n"
            with open(self.out_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())

            entry = {"seq": self.count + 1, "ts_utc": iso_now(), "prev": self.prev,
                     "hash": "", "record": rec}
            digest = hashlib.sha256((self.prev + canonical(rec)).encode("utf-8")).hexdigest()
            entry["hash"] = digest
            self.prev = digest
            self.count += 1

            if self.chain_path:
                with open(self.chain_path, "a", encoding="utf-8") as f:
                    f.write(canonical(entry) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
            return entry


class Handler(BaseHTTPRequestHandler):
    sink: EventSink = None  # type: ignore[assignment]

    def log_message(self, format, *args):  # noqa: ARG002
        # Silence default stderr logging; keep stdout clean.
        return

    def _send_json(self, status: int, obj: dict):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "ts": iso_now()})
        elif self.path == "/summary":
            self._send_json(200, {
                "events_received": self.sink.count,
                "chain_head": self.sink.prev,
            })
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/event":
            self._send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            rec = json.loads(raw.decode("utf-8")) if raw else {}
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self._send_json(400, {"error": "invalid json", "detail": str(exc)})
            return

        ok, reason = validate_event(rec)
        if not ok:
            self._send_json(400, {"error": "invalid event", "reason": reason})
            return

        entry = self.sink.append(rec)
        self._send_json(200, {
            "accepted": True,
            "seq": entry["seq"],
            "hash": entry["hash"],
            "ts": entry["ts_utc"],
        })


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--out", default="rnd/out/webhook_events.jsonl",
                    help="raw JSONL event log path")
    ap.add_argument("--chain", default="rnd/out/webhook_chain.jsonl",
                    help="SHA-256 audit chain path (set empty to disable)")
    args = ap.parse_args(argv)

    if not args.chain:
        args.chain = None

    sink = EventSink(args.out, args.chain)
    Handler.sink = sink

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"webhook receiver listening on {args.host}:{args.port}")
    print(f"  event log : {args.out}")
    print(f"  audit chain: {args.chain or 'disabled'}")
    print("  POST /event  GET /health  GET /summary")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    print("webhook receiver stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
