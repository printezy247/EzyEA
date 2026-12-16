#!/usr/bin/env python3
"""Ingest MT5 Strategy Tester reports into a normalized schema for analyze.py.

Supports:
  * EA CSV report (same parser contract as analyze.py)
  * MT5 HTML report tables (Strategy Tester "Report" saved as HTML)
  * MT5 XML report (<report>...</report> with <trade> rows) - best effort

Output JSON schema:
  {"source": name, "trades": [{"id","direction","pnl","lots","capture"}], "summary": {}}

Usage:
  python3 ingest_mt5.py report.html -o stage0.json
  python3 ingest_mt5.py report.csv  -o stage0.json
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET


def _read_text(path):
    """Read a report as text, honouring a UTF-16 BOM.

    MT5 writes HTML reports as UTF-16LE with a BOM (\\xff\\xfe); decoding
    those as UTF-8 yields a string with no parsable tags at all.
    """
    raw = open(path, "rb").read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def _f(v, default=0.0):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


def from_csv(path):
    trades = []
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rd = csv.DictReader(f)
        for row in rd:
            if not row.get("SetupID") or row["SetupID"] == "SUMMARY":
                break
            trades.append({
                "id": row.get("SetupID", "?"),
                "direction": row.get("Direction", ""),
                "pnl": _f(row.get("NetProfit")),
                "lots": _f(row.get("EntryLots")),
                "capture": _f(row.get("ProfitCapturePct")),
            })
    return trades


def from_html(path):
    """Parse an MT5 HTML tester report into closed trades.

    MT5's report holds two tables. The second one carries an "Orders"
    section (no P&L) followed by a "Deals" section whose header includes
    Deal/Direction/Profit. Only Direction=out rows are closed trades —
    the rest are entries (Profit 0.00) and the initial balance row, which
    would otherwise be counted as profit.

    Falls back to the summary "Total Net Profit" cell if no Deals table is
    found (e.g. a report with no trades).
    """
    text = _read_text(path)
    rows = []
    header = None
    for table in re.findall(r"<table[^>]*>(.*?)</table>", text, re.I | re.S):
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.I | re.S):
            cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                     for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.I | re.S)]
            if not cells:
                continue
            # The Deals header is the one that has both a Deal and a Profit
            # column; the Orders header above it must not be used.
            if "Profit" in cells and "Deal" in cells:
                header = cells
                continue
            if header and len(cells) == len(header):
                rec = dict(zip(header, cells))
                if rec.get("Direction") != "out":
                    continue  # entries and the balance row carry no P&L
                pnl = _f(rec.get("Profit"))
                if not pnl and not rec.get("Profit"):
                    continue
                rows.append({
                    "id": rec.get("Deal", "?"),
                    "direction": (rec.get("Type") or "").upper(),
                    "pnl": pnl,
                    "lots": _f(str(rec.get("Volume", "")).split("/")[0]),
                    "capture": 0.0,
                })
    if not rows:
        m = re.search(r"Total Net Profit\s*</td>\s*<td[^>]*>\s*([-\d.,\s ]+)", text, re.I)
        if m:
            rows.append({"id": "SUMMARY", "direction": "", "pnl": _f(m.group(1)),
                         "lots": 0.0, "capture": 0.0})
    return rows


def from_xml(path):
    tree = ET.parse(path)
    root = tree.getroot()
    trades = []
    for node in root.iter():
        if node.tag.lower() not in ("trade", "deal", "order"):
            continue
        def get(name):
            for k, v in node.attrib.items():
                if k.lower() == name:
                    return v
            for child in node:
                if child.tag.lower() == name:
                    return child.text
            return None
        trades.append({
            "id": get("order") or get("ticket") or "?",
            "direction": (get("type") or "").upper(),
            "pnl": _f(get("profit") or get("netprofit")),
            "lots": _f(get("volume") or get("lots")),
            "capture": 0.0,
        })
    return trades


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report", help="MT5 HTML/XML report or EA CSV")
    ap.add_argument("-o", "--out", required=True, help="output normalized JSON")
    args = ap.parse_args(argv)
    ext = os.path.splitext(args.report)[1].lower()
    if ext == ".csv":
        trades = from_csv(args.report)
    elif ext in (".htm", ".html"):
        trades = from_html(args.report)
    elif ext == ".xml":
        trades = from_xml(args.report)
    else:
        print("unsupported report extension: " + ext, file=sys.stderr)
        return 2
    out = {"source": os.path.basename(args.report), "trades": trades,
           "summary": {"ingested": len(trades)}}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"ingested {len(trades)} trades -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
