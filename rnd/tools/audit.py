#!/usr/bin/env python3
"""TradeMemory-style tamper-evident audit chain for EzyMap R&D runs.

Each JSONL record is SHA-256 hashed; every hash links to the previous one
(forward chain). Any edit to a past record breaks all later links. This is the
MIT-licensed *pattern* from mnemox-ai/tradememory-protocol, implemented
self-contained with the Python stdlib (no broker keys, no MCP server).

Usage:
  python3 audit.py append --in events.jsonl --out chain.jsonl
  python3 audit.py verify --in chain.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone

GENESIS = "0" * 64


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def append(src: str, dst: str) -> int:
    prev = GENESIS
    count = 0
    with open(src, encoding="utf-8", errors="replace") as fi, \
         open(dst, "w", encoding="utf-8") as fo:
        for line in fi:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = canonical(rec)
            digest = hashlib.sha256((prev + payload).encode("utf-8")).hexdigest()
            entry = {
                "seq": count + 1,
                "ts_utc": datetime.now(timezone.utc).isoformat(),
                "prev": prev,
                "hash": digest,
                "record": rec,
            }
            fo.write(canonical(entry) + "\n")
            prev = digest
            count += 1
    print(f"chained {count} records -> {dst}")
    return 0


def verify(path: str) -> int:
    prev = GENESIS
    count = 0
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            entry = json.loads(line)
            payload = canonical(entry.get("record", {}))
            expected = hashlib.sha256((prev + payload).encode("utf-8")).hexdigest()
            if entry.get("prev") != prev or entry.get("hash") != expected:
                print(f"CHAIN BROKEN at line {i}: seq={entry.get('seq')}", file=sys.stderr)
                return 1
            if entry.get("seq") != count + 1:
                print(f"SEQ MISMATCH at line {i}: got {entry.get('seq')}, expected {count+1}",
                      file=sys.stderr)
                return 1
            prev = expected
            count += 1
    print(f"chain OK: {count} records verified")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("append")
    a.add_argument("--in", dest="src", required=True)
    a.add_argument("--out", dest="dst", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--in", dest="src", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "append":
        return append(args.src, args.dst)
    return verify(args.src)


if __name__ == "__main__":
    sys.exit(main())
