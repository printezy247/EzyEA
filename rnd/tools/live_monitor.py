#!/usr/bin/env python3
"""Optional live monitor for a locally running MT5 terminal.

Uses vdemydiuk/mtapi's PyMtApi5 (MIT) to stream deals/positions from the
MtApi5 expert attached to a chart into the generic EA event JSONL format
(see rnd/schema/EA_EVENT_SCHEMA.md). This tool does NOT place orders; it is
read-only. Output fields match the generic schema: ts, symbol, magic, code, msg.

Setup (on the machine running MT5):
  1. Install MtApi5 from https://github.com/vdemydiuk/mtapi (see repo README):
     - Copy MtApi5.ex5 into MQL5/Experts/ of the terminal data folder.
     - Copy MT5Connector.dll (shipped as MT5Connector5.dll in the MSI) into
       the system DLL path the terminal resolves (Windows System32).
  2. Attach the MtApi5 EA to any chart, note the WebSocket port (default 8228).
  3. The Python client (PyMtApi5) is vendored at rnd/vendor/PyMtApi5 (MIT) —
     no PYTHONPATH setup needed. Only `pip install websockets` is required.
  4. Then:
     python3 live_monitor.py --host 127.0.0.1 --port 8228 \
         --symbol BTCUSD --magic 2475176 \
         --out live_events.jsonl --poll-seconds 5

The emitted JSONL uses the generic EA event schema so
`analyze.py --events live_events.jsonl` works unchanged.

If PyMtApi5 is unavailable, this exits with a clear message; the offline
file-based ingest path (ingest_mt5.py) remains the primary workflow.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

try:
    # Vendored copy ships with this repo (rnd/vendor/PyMtApi5, MIT).
    _vendor = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           os.pardir, "vendor")
    if _vendor not in sys.path:
        sys.path.insert(0, _vendor)
    from PyMtApi5 import Mt5ApiClient  # type: ignore
    HAVE_MTAPI = True
except Exception:
    HAVE_MTAPI = False


def iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8228)
    ap.add_argument("--out", default="live_events.jsonl")
    ap.add_argument("--poll-seconds", type=float, default=5.0)
    ap.add_argument("--once", action="store_true", help="one snapshot then exit")
    ap.add_argument("--symbol", default="", help="symbol tag for emitted events")
    ap.add_argument("--magic", type=int, default=0, help="magic tag for emitted events")
    args = ap.parse_args(argv)

    if not HAVE_MTAPI:
        print("PyMtApi5 not importable. Install from https://github.com/vdemydiuk/mtapi "
              "and set PYTHONPATH to the folder containing PyMtApi5/. "
              "No connection attempted (read-only tool).", file=sys.stderr)
        return 3

    try:
        client = Mt5ApiClient(args.host, args.port)
        client.connect()
    except Exception as exc:
        print(f"Cannot connect to MtApi5 expert at {args.host}:{args.port}: {exc}\n"
              "Attach the MtApi5 EA to a chart in the MT5 terminal (default "
              "port 8228) and try again. Offline ingest path unaffected.",
              file=sys.stderr)
        return 3

    seen = set()
    with client, \
         open(args.out, "a", encoding="utf-8") as fo:
        while True:
            try:
                deals = client.get_deals() or []
            except Exception as exc:
                print(f"poll failed: {exc}", file=sys.stderr)
                deals = []
            for d in deals:
                ticket = d.get("ticket") or d.get("order")
                if ticket is None or ticket in seen:
                    continue
                seen.add(ticket)
                rec = {
                    "ts": iso(),
                    "symbol": d.get("symbol", args.symbol or ""),
                    "magic": int(d.get("magic", args.magic or 0) or 0),
                    "code": "ENTRY" if "in" in str(d.get("entry", "")).lower() else "CLOSE",
                    "msg": f"ticket={ticket} profit={d.get('profit', 0)} volume={d.get('volume', 0)}",
                }
                fo.write(json.dumps(rec, separators=(",", ":")) + "\n")
                fo.flush()
            if args.once:
                break
            time.sleep(args.poll_seconds)


if __name__ == "__main__":
    sys.exit(main())