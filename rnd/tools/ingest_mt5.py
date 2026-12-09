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
    """Parse an MT5 HTML tester report. Looks for a table with ORDER/DEAL rows.

    MT5 HTML reports use <th> headers then <tr> cells. We locate the Profit
    column and sum per order where possible; if no per-order table is found we
    fall back to reading any 'Total Net Profit' cell (single-trade summary).
    """
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    rows = []
    # generic table parse
    tables = re.findall(r"<table[^>]*>(.*?)</table>", text, re.I | re.S)
    header = None
    for table in tables:
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.I | re.S):
            cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                     for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.I | re.S)]
            if not cells:
                continue
            if any(c.lower() in ("order", "deal", "symbol") for c in cells) and header is None:
                header = cells
                continue
            if header:
                rec = dict(zip(header, cells))
                pnl_raw = next((rec[k] for k in rec if k.lower() in ("profit", "net profit")), "0")
                pnl = _f(pnl_raw)
                rows.append({
                    "id": rec.get("Order", rec.get("DEAL", "?")),
                    "direction": ("BUY" if "buy" in str(rec).lower() else
                                  "SELL" if "sell" in str(rec).lower() else ""),
                    "pnl": pnl,
                    "lots": _f(next((rec[k] for k in rec if "volume" in k.lower()), 0)),
                    "capture": 0.0,
                })
    if not rows:
        m = re.search(r"Total Net Profit\s*</td>\s*<td[^>]*>\s*([-\d.,]+)", text, re.I)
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
