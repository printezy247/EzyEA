#!/usr/bin/env python3
"""Optional FastAPI/OpenAPI webhook receiver for MT5 EA events.

Requires: pip install fastapi uvicorn

Same contract as webhook_receiver.py (stdlib) but with OpenAPI docs,
SSE-style /stream endpoint, and automatic request validation. Use this
variant when you want a browsable API (http://host:8080/docs) and
programmable event streaming.

MT5 EAs POST JSON events via MQL5 WebRequest():
  string payload = "{\"ts\":\"...\",\"symbol\":\"BTCUSD\",\"magic\":2475176,\"code\":\"ENTRY\",\"msg\":\"...\"}";
  WebRequest("POST", "http://your-server:8080/event",
             "Content-Type: application/json\r\n", payload);

Usage:
  pip install fastapi uvicorn
  python3 rnd/server/webhook_receiver_fastapi.py --host 0.0.0.0 --port 8080 \
      --out rnd/out/webhook_events.jsonl \
      --chain rnd/out/webhook_chain.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
from datetime import datetime, timezone

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import JSONResponse
    import uvicorn
except Exception as exc:  # pragma: no cover - imported only when FastAPI present
    print("FastAPI/uvicorn not installed: pip install fastapi uvicorn", file=sys.stderr)
    raise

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


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_event(rec: dict) -> tuple[bool, str]:
    if not isinstance(rec, dict):
        return False, "body is not a JSON object"
    for f in REQUIRED_FIELDS:
        if f not in rec or rec[f] in (None, ""):
            return False, f"missing or empty field: {f}"
    code = str(rec.get("code", ""))
    if code not in VALID_CODES and not code.startswith(GUARD_PREFIX):
        pass  # accept custom codes, do not reject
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
        for p in (out_path, chain_path):
            if p:
                os.makedirs(os.path.dirname(p) or ".", exist_ok=True)

    def append(self, rec: dict) -> dict:
        with self.lock:
            line = canonical(rec) + "\n"
            with open(self.out_path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())

            entry = {"seq": self.count + 1, "ts_utc": iso_now(), "prev": self.prev,
                     "hash": "", "record": rec}
            digest = sha256(self.prev + canonical(rec))
            entry["hash"] = digest
            self.prev = digest
            self.count += 1

            if self.chain_path:
                with open(self.chain_path, "a", encoding="utf-8") as f:
                    f.write(canonical(entry) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
            return entry


app = FastAPI(
    title="EzyEA Webhook Receiver",
    description="MT5 EA event ingestion via WebRequest() — SHA-256 chained audit log.",
    version="1.0.0",
)
sink: EventSink | None = None  # type: ignore[assignment]


@app.post("/event", tags=["events"], summary="Receive an MT5 EA event")
async def post_event(payload: dict):
    if sink is None:
        raise HTTPException(status_code=503, detail="sink not initialized")
    ok, reason = validate_event(payload)
    if not ok:
        raise HTTPException(status_code=400, detail={"error": "invalid event", "reason": reason})
    entry = sink.append(payload)
    return {"accepted": True, "seq": entry["seq"], "hash": entry["hash"], "ts": entry["ts_utc"]}


@app.get("/health", tags=["ops"], summary="Health check")
async def health():
    return {"status": "ok", "ts": iso_now()}


@app.get("/summary", tags=["ops"], summary="Event count and chain head")
async def summary():
    if sink is None:
        raise HTTPException(status_code=503, detail="sink not initialized")
    return {"events_received": sink.count, "chain_head": sink.prev}


def main(argv=None) -> int:
    global sink
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--out", default="rnd/out/webhook_events.jsonl")
    ap.add_argument("--chain", default="rnd/out/webhook_chain.jsonl")
    args = ap.parse_args(argv)

    if not args.chain:
        args.chain = None

    sink = EventSink(args.out, args.chain)
    print(f"FastAPI webhook receiver listening on {args.host}:{args.port}")
    print(f"  event log : {args.out}")
    print(f"  audit chain: {args.chain or 'disabled'}")
    print("  POST /event  GET /health  GET /summary  GET /docs")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
