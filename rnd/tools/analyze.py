#!/usr/bin/env python3
"""Offline analyzer for any MT5 EA backtest / live run.

Inputs (any subset):
  * EA CSV report            (any MT5 EA CSV with a profit column)
  * EA JSONL event log       (generic EA event schema: ts,symbol,magic,code,msg)
  * MT5 tester report        (HTML/XML) via ingest_mt5.py -> normalized JSON

Output:
  * <out>/summary.json  - machine-readable metrics for AI agents
  * <out>/dashboard.html - self-contained HTML dashboard (no server, no deps)

Usage:
  python3 analyze.py --csv report.csv --events events.jsonl --out rnd/out
  python3 analyze.py --csv report.csv --title "My EA v2" --ea-name "MyEA" --out rnd/out
  python3 analyze.py --normalized stage0.json stage1.json --out rnd/out
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime

# ---------------------------------------------------------------- parsing ---

# Column name aliases so the analyzer works with ANY MT5 EA CSV, not just EzyMap.
_ID_ALIASES = ("setupid", "ticket", "order", "deal", "id", "setup")
_DIR_ALIASES = ("direction", "type", "ordertype", "side", "direction")
_PNL_ALIASES = ("netprofit", "profit", "pnl", "net profit", "net_profit")
_LOTS_ALIASES = ("entrylots", "lots", "volume", "entry_lots")
_CAP_ALIASES = ("profitcapturepct", "capture", "profit_capture_pct", "capture_pct")


def _pick(row: dict, aliases: tuple[str, ...], default=""):
    lower = {str(k).lower(): v for k, v in row.items()}
    for a in aliases:
        if a in lower and lower[a] not in (None, ""):
            return lower[a]
    return default


def _f(v, default=0.0):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default


def parse_ea_csv(path: str) -> dict:
    """Parse any MT5 EA CSV report into the generic trade schema."""
    rows, summary = [], {}
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f)
        header = None
        for row in reader:
            if not row:
                continue
            if row[0] in ("SUMMARY", "Summary", "summary"):
                for r2 in reader:
                    if r2 and len(r2) >= 2 and r2[0]:
                        summary[r2[0]] = r2[1]
                break
            if header is None:
                header = [str(c).strip() for c in row]
                continue
            rec = {header[i]: row[i] if i < len(row) else "" for i in range(len(header))}
            rows.append(rec)

    trades = []
    for r in rows:
        pnl = _f(_pick(r, _PNL_ALIASES, "0"))
        trades.append({
            "id": _pick(r, _ID_ALIASES, "?"),
            "direction": _pick(r, _DIR_ALIASES, ""),
            "pnl": pnl,
            "lots": _f(_pick(r, _LOTS_ALIASES)),
            "capture": _f(_pick(r, _CAP_ALIASES)),
        })
    return {"source": os.path.basename(path), "trades": trades, "summary": summary}


def parse_events(path: str) -> dict:
    events = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return {"source": os.path.basename(path), "events": events}


def parse_normalized(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- metrics ---

def metrics(trades: list[dict]) -> dict:
    if not trades:
        return {"trades": 0, "verdict": "NO DATA"}
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    total = sum(pnls)
    gross_win = sum(wins)
    gross_loss = -sum(losses)
    pf = (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0)
    # equity curve -> max drawdown
    eq, peak, mdd = 0.0, 0.0, 0.0
    for p in pnls:
        eq += p
        peak = max(peak, eq)
        mdd = max(mdd, peak - eq)
    avg_win = statistics.mean(wins) if wins else 0.0
    avg_loss = statistics.mean(losses) if losses else 0.0
    wr = len(wins) / len(trades) * 100
    expect = (wr / 100) * avg_win + (1 - wr / 100) * avg_loss
    sample = len(trades)
    return {
        "trades": sample,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(wr, 2),
        "net_profit": round(total, 2),
        "profit_factor": round(pf, 3) if math.isfinite(pf) else "inf",
        "expectancy": round(expect, 2),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "max_drawdown": round(mdd, 2),
        "sample_gate_pass": sample >= 30,
        "verdict": "SAMPLE TOO SMALL" if sample < 30 else ("PF<1" if pf < 1 else "POSITIVE EDGE"),
        "win_rate_is_decision_metric": False,
    }


def event_summary(events: list[dict]) -> dict:
    """Generic event summary — no EA-specific hardcoded codes."""
    codes = Counter(e.get("code", "INFO") for e in events)
    guard_blocks = sum(c for code, c in codes.items()
                       if "guard" in code.lower() or "block" in code.lower())
    return {
        "total_events": len(events),
        "by_code": dict(codes.most_common()),
        "guard_blocks": guard_blocks,
        "first_ts": min((e.get("ts", "") for e in events), default=""),
        "last_ts": max((e.get("ts", "") for e in events), default=""),
    }


# ---------------------------------------------------------------- reporting -

def render_html(stages: dict[str, dict], ev: dict | None, title: str) -> str:
    cards = []
    for name, d in stages.items():
        m = d["metrics"]
        # A stage with no trades returns a short metrics dict (trades/verdict
        # only), so every other field needs a default — an empty backtest
        # must still render a dashboard instead of crashing.
        if not m.get("trades"):
            cards.append(f"""
        <div class="card">
          <h2>{html.escape(name)}</h2>
          <div class="grid">
            <div><span>Trades</span><b>0</b></div>
            <div><span>Verdict</span><b>{html.escape(str(m.get('verdict', 'NO DATA')))}</b></div>
          </div>
        </div>""")
            continue
        cards.append(f"""
        <div class="card">
          <h2>{html.escape(name)}</h2>
          <div class="grid">
            <div><span>Trades</span><b>{m['trades']}</b></div>
            <div><span>Win rate</span><b>{m['win_rate_pct']}%</b></div>
            <div><span>Net profit</span><b>{m['net_profit']}</b></div>
            <div><span>Profit factor</span><b>{m['profit_factor']}</b></div>
            <div><span>Expectancy</span><b>{m['expectancy']}</b></div>
            <div><span>Max DD</span><b>{m['max_drawdown']}</b></div>
            <div><span>Sample gate</span><b>{'PASS' if m['sample_gate_pass'] else 'FAIL (&lt;30)'}</b></div>
            <div><span>Verdict</span><b>{html.escape(str(m['verdict']))}</b></div>
          </div>
        </div>""")
    ev_html = ""
    if ev:
        rows = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>"
            for k, v in sorted(ev["by_code"].items())
        )
        ev_html = f"""
        <div class="card"><h2>Event log — {ev['total_events']} events</h2>
        <p>Window: {html.escape(ev['first_ts'])} → {html.escape(ev['last_ts'])}</p>
        <table><tr><th>Code</th><th>Count</th></tr>{rows}</table></div>"""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
body{{font:14px system-ui;background:#0e1117;color:#e6edf3;margin:24px}}
h1{{font-size:20px}} .card{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:16px;margin:12px 0}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}}
.grid div{{background:#0d1117;border-radius:6px;padding:10px}}
span{{display:block;color:#8b949e;font-size:12px}} b{{font-size:17px}}
table{{border-collapse:collapse}} td,th{{border:1px solid #30363d;padding:4px 10px;text-align:left}}
.warn{{color:#d29922}} .good{{color:#3fb950}}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p class="warn">Win rate is a reported metric, not a decision metric. Judge by expectancy + profit factor.</p>
{''.join(cards)}
{ev_html}
</body></html>"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", nargs="*", default=[], help="EA CSV reports")
    ap.add_argument("--events", nargs="*", default=[], help="EA JSONL event logs")
    ap.add_argument("--normalized", nargs="*", default=[], help="normalized JSON from ingest_mt5.py")
    ap.add_argument("--out", default="rnd/out", help="output directory")
    ap.add_argument("--title", default="EA backtest dashboard",
                    help="dashboard / page title")
    ap.add_argument("--ea-name", default="EA",
                    help="EA name shown in summary header")
    args = ap.parse_args(argv)

    stages: dict[str, dict] = {}
    for p in args.csv:
        d = parse_ea_csv(p)
        stages[d["source"]] = {"source": d["source"], "trades": d["trades"],
                               "metrics": metrics(d["trades"]), "raw_summary": d["summary"]}
    for p in args.normalized:
        d = parse_normalized(p)
        stages[d.get("source", os.path.basename(p))] = {
            "source": d.get("source", os.path.basename(p)),
            "trades": d.get("trades", []),
            "metrics": metrics(d.get("trades", [])),
        }
    ev = None
    if args.events:
        merged = []
        for p in args.events:
            merged += parse_events(p)["events"]
        ev = event_summary(merged)

    os.makedirs(args.out, exist_ok=True)
    summary = {"generated_at": datetime.utcnow().isoformat() + "Z",
               "ea_name": args.ea_name,
               "title": args.title,
               "stages": stages, "events": ev}
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)
    with open(os.path.join(args.out, "dashboard.html"), "w", encoding="utf-8") as f:
        f.write(render_html(stages, ev, args.title))
    print(f"wrote {args.out}/summary.json and dashboard.html "
          f"({len(stages)} stages, {ev['total_events'] if ev else 0} events)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
