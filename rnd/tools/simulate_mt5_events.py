#!/usr/bin/env python3
"""End-to-end simulation of live MT5 events flowing into the EzyEA pipeline.

Starts the stdlib webhook_receiver.py in-process, POSTs synthetic MT5 trade
events (as an EA would via WebRequest()), then verifies:
  1. Events landed in the raw JSONL event log.
  2. The SHA-256 audit chain is intact (audit.py verify).
  3. analyze.py builds a valid dashboard.html + summary.json from the events.

This proves the full live-data-flow: MT5 EA -> webhook -> JSONL -> analyzer -> dashboard.

Usage:
  python3 rnd/tools/simulate_mt5_events.py --out rnd/out/sim
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def start_receiver(port: int, out_path: str, chain_path: str):
    """Launch webhook_receiver.py as a subprocess; return the Popen handle."""
    receiver = os.path.join(REPO, "rnd/server/webhook_receiver.py")
    proc = subprocess.Popen(
        [sys.executable, receiver,
         "--host", "127.0.0.1", "--port", str(port),
         "--out", out_path, "--chain", chain_path],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    # Wait for the receiver to accept connections.
    for _ in range(50):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status == 200:
                return proc
        except Exception:
            pass
        time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("webhook receiver did not start in time")


def post_event(port: int, event: dict) -> dict:
    """POST one event to the receiver; return parsed JSON response."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    body = json.dumps(event)
    conn.request("POST", "/event", body=body,
                 headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read().decode("utf-8")
    conn.close()
    return {"status": resp.status, "body": data}


def read_jsonl(path: str) -> list[dict]:
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--out", default="rnd/out/sim",
                    help="output dir for sim event log + chain + dashboard")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    out_log = os.path.join(args.out, "sim_events.jsonl")
    chain = os.path.join(args.out, "sim_chain.jsonl")

    # Synthetic MT5 events an EA might emit.
    events = [
        {"ts": iso_now(), "symbol": "BTCUSD", "magic": 2475176,
         "code": "READY", "msg": "EA attached to chart"},
        {"ts": iso_now(), "symbol": "BTCUSD", "magic": 2475176,
         "code": "ENTRY", "msg": "ticket=1001 buy 0.10 @ 67120.50"},
        {"ts": iso_now(), "symbol": "BTCUSD", "magic": 2475176,
         "code": "GUARD_HIGH_VOL_BLOCK", "msg": "spread 45 pips > max 20"},
        {"ts": iso_now(), "symbol": "BTCUSD", "magic": 2475176,
         "code": "PARTIAL_TP", "msg": "ticket=1001 closed 50% @ 67250.00"},
        {"ts": iso_now(), "symbol": "BTCUSD", "magic": 2475176,
         "code": "CLOSE", "msg": "ticket=1001 closed @ 67300.00 pnl=+179.50"},
        {"ts": iso_now(), "symbol": "BTCUSD", "magic": 2475176,
         "code": "RECONCILE", "msg": "equity synced with terminal"},
    ]

    print(f"Starting webhook receiver on port {args.port} ...")
    proc = start_receiver(args.port, out_log, chain)

    try:
        print(f"Posting {len(events)} synthetic MT5 events ...")
        accepted = 0
        for ev in events:
            r = post_event(args.port, ev)
            if r["status"] == 200:
                accepted += 1
                print(f"  accepted {ev['code']}: {r['body'][:80]}")
            else:
                print(f"  REJECTED {ev['code']}: {r['body'][:120]}")

        # Give the receiver a moment to flush.
        time.sleep(0.5)

        # --- Verification 1: events landed in raw JSONL ---
        logged = read_jsonl(out_log)
        assert len(logged) == accepted, f"logged {len(logged)} != accepted {accepted}"
        print(f"\nVerified: {len(logged)} events in {out_log}")

        # --- Verification 2: audit chain intact ---
        r = subprocess.run([sys.executable, "rnd/tools/audit.py", "verify",
                            "--in", chain], capture_output=True, text=True)
        assert r.returncode == 0, f"chain verify failed: {r.stderr}"
        print(f"Verified: SHA-256 audit chain intact ({r.stdout.strip()})")

        # Tamper detection: flip a byte in the chain -> verify must fail.
        lines = open(chain, encoding="utf-8").read().splitlines()
        tampered = chain + ".tampered"
        with open(tampered, "w", encoding="utf-8") as f:
            for i, line in enumerate(lines):
                if i == 1:  # corrupt second record
                    obj = json.loads(line)
                    obj["record"]["msg"] = "TAMPERED"
                    f.write(json.dumps(obj, sort_keys=True,
                                       separators=(",", ":")) + "\n")
                else:
                    f.write(line + "\n")
        r = subprocess.run([sys.executable, "rnd/tools/audit.py", "verify",
                            "--in", tampered], capture_output=True, text=True)
        assert r.returncode == 1, "tamper not detected!"
        print("Verified: tamper detection works (chain verify fails on edit)")

        # --- Verification 3: analyzer builds dashboard from events ---
        r = subprocess.run(
            [sys.executable, "rnd/tools/analyze.py",
             "--events", out_log,
             "--out", os.path.join(args.out, "dashboard"),
             "--title", "Simulated Live EA — BTCUSD",
             "--ea-name", "SimEA"],
            capture_output=True, text=True)
        assert r.returncode == 0, f"analyze failed: {r.stderr}"
        dashboard = os.path.join(args.out, "dashboard", "dashboard.html")
        summary = os.path.join(args.out, "dashboard", "summary.json")
        assert os.path.exists(dashboard), "dashboard.html not produced"
        assert os.path.exists(summary), "summary.json not produced"
        with open(summary, encoding="utf-8") as f:
            s = json.load(f)
        print(f"Verified: dashboard built ({dashboard})")
        print(f"  events={s['events']['total_events']} "
              f"by_code={s['events']['by_code']}")

        print(f"\nEnd-to-end simulation PASS. Artifacts in {args.out}/")
        print(f"  Open {dashboard} in a browser to see the live dashboard.")
        return 0

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
