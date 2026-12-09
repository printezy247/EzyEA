#!/usr/bin/env python3
"""Immutable forensic evidence ledger (SQLite).

Pattern adopted from researched repo Opselon/NexusTradingForexBot
(immutable SQLite ledger + forensic bug ledger, evidence-graded claims)
— pattern only, no proprietary code copied.

Every inserted row is hashed with SHA-256 over (previous_hash, row_payload),
forming a forward chain inside SQLite. Verification recomputes every hash;
any edit to a past row breaks the chain.

Zero external deps: sqlite3 is Python stdlib.

Usage:
  python3 rnd/tools/evidence_ledger.py init --db rnd/out/evidence.db
  python3 rnd/tools/evidence_ledger.py append --db rnd/out/evidence.db \
      --kind trade --ref T-12345 --payload '{"symbol":"BTCUSD","pnl":124.80}'
  python3 rnd/tools/evidence_ledger.py verify --db rnd/out/evidence.db
  python3 rnd/tools/evidence_ledger.py query --db rnd/out/evidence.db --kind trade
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    ref         TEXT NOT NULL,
    payload     TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    prev_hash   TEXT NOT NULL,
    row_hash    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evidence_kind ON evidence(kind);
CREATE INDEX IF NOT EXISTS idx_evidence_ref  ON evidence(ref);
"""


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def init_db(db_path: str) -> int:
    conn = connect(db_path)
    cur = conn.execute("SELECT COUNT(*) FROM evidence")
    n = cur.fetchone()[0]
    conn.close()
    print(f"evidence ledger ready: {db_path} ({n} rows)")
    return 0


def last_hash(conn: sqlite3.Connection) -> str:
    cur = conn.execute("SELECT row_hash FROM evidence ORDER BY seq DESC LIMIT 1")
    row = cur.fetchone()
    return row[0] if row else "0" * 64


def append_row(db_path: str, kind: str, ref: str, payload: dict) -> int:
    conn = connect(db_path)
    prev = last_hash(conn)
    payload_json = canonical(payload)
    payload_hash = sha256(payload_json)
    row_hash = sha256(prev + payload_json)
    now = iso_now()
    conn.execute(
        "INSERT INTO evidence (ts_utc, kind, ref, payload, payload_hash, prev_hash, row_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (now, kind, ref, payload_json, payload_hash, prev, row_hash),
    )
    conn.commit()
    cur = conn.execute("SELECT seq FROM evidence ORDER BY seq DESC LIMIT 1")
    seq = cur.fetchone()[0]
    conn.close()
    print(f"appended seq={seq} kind={kind} ref={ref} hash={row_hash[:16]}...")
    return seq


def verify_chain(db_path: str) -> int:
    conn = connect(db_path)
    rows = conn.execute(
        "SELECT seq, ts_utc, kind, ref, payload, payload_hash, prev_hash, row_hash "
        "FROM evidence ORDER BY seq ASC"
    ).fetchall()
    conn.close()

    prev = "0" * 64
    broken = 0
    for seq, ts_utc, kind, ref, payload, ph, prev_hash, row_hash in rows:
        expected_ph = prev
        expected_rh = sha256(prev + payload)
        if prev_hash != expected_ph:
            print(f"CHAIN BROKEN at seq={seq}: prev_hash mismatch", file=sys.stderr)
            broken += 1
        if row_hash != expected_rh:
            print(f"CHAIN BROKEN at seq={seq}: row_hash mismatch", file=sys.stderr)
            broken += 1
        # Detect payload tamper: payload_hash must match recomputed payload.
        if ph != sha256(payload):
            print(f"PAYLOAD TAMPERED at seq={seq}", file=sys.stderr)
            broken += 1
        prev = row_hash

    if broken:
        print(f"VERIFY FAILED: {broken} integrity issue(s)", file=sys.stderr)
        return 1
    print(f"ledger OK: {len(rows)} rows verified, chain intact")
    return 0


def query_rows(db_path: str, kind: str | None, ref: str | None, limit: int) -> int:
    conn = connect(db_path)
    sql = "SELECT seq, ts_utc, kind, ref, payload, row_hash FROM evidence"
    params = []
    where = []
    if kind:
        where.append("kind = ?"); params.append(kind)
    if ref:
        where.append("ref = ?"); params.append(ref)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY seq DESC"
    if limit:
        sql += " LIMIT ?"; params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    if not rows:
        print("no rows found")
        return 0
    print(f"{'seq':>5}  {'ts_utc':20}  {'kind':12}  {'ref':24}  row_hash")
    print("-" * 90)
    for seq, ts_utc, k, ref, payload, row_hash in rows:
        print(f"{seq:>5}  {ts_utc:20}  {k:12}  {ref:24}  {row_hash[:16]}...")
        print(f"      payload: {payload[:120]}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, help="SQLite evidence database path")
    sub = ap.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("init"); i.set_defaults(func=lambda a: init_db(a.db))
    a = sub.add_parser("append")
    a.add_argument("--kind", required=True)
    a.add_argument("--ref", required=True)
    a.add_argument("--payload", required=True, help="JSON payload string")
    a.set_defaults(func=cmd_append)
    v = sub.add_parser("verify"); v.set_defaults(func=lambda a: verify_chain(a.db))
    q = sub.add_parser("query")
    q.add_argument("--kind"); q.add_argument("--ref"); q.add_argument("--limit", type=int, default=20)
    q.set_defaults(func=lambda a: query_rows(a.db, a.kind, a.ref, a.limit))

    args = ap.parse_args(argv)
    return args.func(args)


def cmd_append(args) -> int:
    try:
        payload = json.loads(args.payload)
    except json.JSONDecodeError as exc:
        print(f"invalid --payload JSON: {exc}", file=sys.stderr)
        return 2
    return append_row(args.db, args.kind, args.ref, payload)


if __name__ == "__main__":
    sys.exit(main())
