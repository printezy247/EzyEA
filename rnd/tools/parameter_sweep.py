#!/usr/bin/env python3
"""Freqtrade-style parameter sweep / hyperopt for any refined MT5 EA.

Generates parameter combinations from an input grid, runs `analyze.py` over
each combination's report CSV + events, collects the metrics, and ranks
results by a chosen objective (profit factor, expectancy, win rate, etc.).

This is the offline planning layer — it does not execute MT5 Strategy
Tester runs itself. You feed it the CSVs/events produced by running the EA
across parameter sets (e.g. via backtest_runner.py or manual tester runs).

Zero new deps: Python stdlib only.

Usage:
  python3 rnd/tools/parameter_sweep.py \
      --param InpTrailArmPips:5,7,10 \
      --param InpTrailInitialDistancePips:7,10,15 \
      --csv-glob "rnd/out/sweep/*_Report.csv" \
      --events-glob "rnd/out/sweep/*_Events_*.jsonl" \
      --objective profit_factor \
      --min-trades 30 \
      --out rnd/out/sweep_summary.json

Outputs:
  --out            JSON with all combinations ranked by objective
  <out>_top.csv    CSV of top-N combinations for human review
  <out>_best.txt   single best combination (copy-paste into EA inputs)

Example EA inputs file (generated):
  InpTrailArmPips=7
  InpTrailInitialDistancePips=10
  ...
"""
from __future__ import annotations

import argparse
import csv
import glob
import itertools
import json
import os
import subprocess
import sys
from datetime import datetime


def parse_param(value: str) -> tuple[str, list[str]]:
    """Parse 'name:v1,v2,v3' -> ('name', ['v1','v2','v3'])."""
    if ":" not in value:
        raise SystemExit(f"--param must be name:v1,v2, got: {value}")
    name, vals = value.split(":", 1)
    return name.strip(), [v.strip() for v in vals.split(",") if v.strip()]


def expand_grid(params: list[tuple[str, list[str]]]) -> list[dict]:
    """Cartesian product of param lists -> list of dicts."""
    if not params:
        return [{}]
    names = [p[0] for p in params]
    value_lists = [p[1] for p in params]
    combos = []
    for combo in itertools.product(*value_lists):
        combos.append(dict(zip(names, combo)))
    return combos


def run_analyze(csv_path: str, events_path: str | None, out_dir: str) -> dict | None:
    """Run analyze.py for one combination; return its summary dict or None."""
    cmd = [sys.executable, "rnd/tools/analyze.py",
           "--csv", csv_path, "--out", out_dir]
    if events_path:
        cmd += ["--events", events_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    summary_path = os.path.join(out_dir, "summary.json")
    if not os.path.exists(summary_path):
        return None
    with open(summary_path, encoding="utf-8") as f:
        return json.load(f)


def score(summary: dict, objective: str) -> float:
    """Extract a scalar score from analyze.py summary for ranking."""
    # Flatten stages; if multiple stages, sum trades / use first valid.
    stages = summary.get("stages", {}) or {}
    if not stages:
        return float("-inf")

    # Aggregate metrics across stages (prefer the stage with most trades).
    best_stage = None
    best_trades = -1
    for name, d in stages.items():
        m = d.get("metrics", {})
        t = m.get("trades", 0)
        if t > best_trades:
            best_trades = t
            best_stage = m
    if best_stage is None:
        return float("-inf")

    if objective == "profit_factor":
        pf = best_stage.get("profit_factor")
        return pf if isinstance(pf, (int, float)) else float("-inf")
    if objective == "expectancy":
        return best_stage.get("expectancy", float("-inf"))
    if objective == "win_rate":
        return best_stage.get("win_rate_pct", float("-inf"))
    if objective == "net_profit":
        return best_stage.get("net_profit", float("-inf"))
    if objective == "sample_gate":
        return 1.0 if best_stage.get("sample_gate_pass") else 0.0
    return float("-inf")


def write_best_inputs(combo: dict, path: str) -> None:
    lines = [f"{k}={v}" for k, v in sorted(combo.items())]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"best inputs written to {path}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--param", action="append", default=[],
                    help="param:name:v1,v2,v3 (repeatable)")
    ap.add_argument("--csv-glob", required=True,
                    help="glob for report CSVs (one per combination)")
    ap.add_argument("--events-glob", default="",
                    help="glob for events JSONL (optional, matched by index)")
    ap.add_argument("--objective", default="profit_factor",
                    help="profit_factor|expectancy|win_rate|net_profit|sample_gate")
    ap.add_argument("--min-trades", type=int, default=30,
                    help="minimum trades for a combination to qualify")
    ap.add_argument("--top", type=int, default=10,
                    help="how many top combinations to emit")
    ap.add_argument("--out", default="rnd/out/sweep_summary.json",
                    help="output JSON path")
    args = ap.parse_args(argv)

    params = [parse_param(p) for p in args.param]
    combos = expand_grid(params)
    print(f"parameter sweep: {len(combos)} combinations")

    csv_files = sorted(glob.glob(args.csv_glob))
    events_files = sorted(glob.glob(args.events_glob)) if args.events_glob else []

    results = []
    for idx, combo in enumerate(combos):
        csv_path = csv_files[idx] if idx < len(csv_files) else None
        events_path = events_files[idx] if idx < len(events_files) else None
        if csv_path is None:
            print(f"  [{idx+1}/{len(combos)}] no CSV for combo {combo}, skipping")
            continue
        combo_dir = os.path.join(os.path.dirname(args.out), f"combo_{idx}")
        os.makedirs(combo_dir, exist_ok=True)
        summary = run_analyze(csv_path, events_path, combo_dir)
        if summary is None:
            print(f"  [{idx+1}/{len(combos)}] analyze failed for {combo}")
            continue
        stages = summary.get("stages", {}) or {}
        trades = sum(d.get("metrics", {}).get("trades", 0) for d in stages.values())
        s = score(summary, args.objective)
        results.append({
            "combo": combo,
            "objective": args.objective,
            "score": s,
            "trades": trades,
            "summary": summary,
            "csv": csv_path,
        })
        print(f"  [{idx+1}/{len(combos)}] {combo} -> {args.objective}={s:.4f} trades={trades}")

    # Filter by min trades, sort by objective desc.
    qualified = [r for r in results if r["trades"] >= args.min_trades]
    qualified.sort(key=lambda r: r["score"], reverse=True)
    top = qualified[: args.top]

    out_dir = os.path.dirname(args.out) or "."
    os.makedirs(out_dir, exist_ok=True)

    out_payload = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "objective": args.objective,
        "min_trades": args.min_trades,
        "total_combinations": len(combos),
        "evaluated": len(results),
        "qualified": len(qualified),
        "top": top,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out_payload, f, indent=2, default=str)

    # Emit top CSV for human review.
    top_csv = args.out.rsplit(".", 1)[0] + "_top.csv"
    with open(top_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if top:
            header = list(top[0]["combo"].keys()) + ["score", "trades"]
            w.writerow(header)
            for r in top:
                row = [r["combo"].get(k, "") for k in top[0]["combo"].keys()]
                row += [round(r["score"], 4), r["trades"]]
                w.writerow(row)
    print(f"top-{len(top)} written to {top_csv}")

    # Emit best inputs file for copy-paste into EA.
    if top:
        best_inputs = args.out.rsplit(".", 1)[0] + "_best.txt"
        write_best_inputs(top[0]["combo"], best_inputs)

    print(f"sweep summary -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
