#!/usr/bin/env python3
"""Run a parameter grid for an MT5 EA and rank the results.

Two modes:

1. Auto-run — from a base ``.set`` file plus an input grid, derive one
   ``.set`` per combination, run the EA in MT5 Strategy Tester under Wine
   through ``backtest_runner.py`` once per ``.set``, then analyse each
   resulting report.
2. Offline — evaluate combinations against report CSVs that already exist
   on disk (``--csv-glob``), one per combination in grid order. Use it when
   reports were produced by manual Strategy Tester runs and no MT5
   toolchain is available here.

Both modes then run ``analyze.py`` over the selected report (plus its JSONL
event log when present), sum trades across stages, and rank by objective.
Artifacts: a JSON summary, a top-N CSV for review, and ``<summary>_best.txt``
holding one ``Key=Value`` line per input of the best combination, which is
also the form MT5 accepts in ``.set`` files.

Python 3 stdlib only; MT5/Wine is required only in auto-run mode. Per-
combination outputs under ``<summary>/sweep_runs/<idx>_<label>/`` are kept so
any single result can be inspected or re-analysed.

Usage (auto-run):
  python3 rnd/tools/parameter_sweep.py \\
      --base-set EzyMap_V3_190_STAGE0_BASELINE.set \\
      --param InpTrailArmPips:5,7,10 \\
      --param InpTrailInitialDistancePips:7,10,15 \\
      --ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 \\
      --terminal /path/to/terminal.exe --mt5-dir /path/to/MT5 \\
      --symbol BTCUSD --timeframe H1 \\
      --backtest-from 2025.01.01 --backtest-to 2025.06.01 \\
      --objective profit_factor --min-trades 30 --run-backtests

Usage (offline):
  python3 rnd/tools/parameter_sweep.py \\
      --param InpTrailArmPips:5,7,10 \\
      --param InpTrailInitialDistancePips:7,10,15 \\
      --csv-glob "rnd/out/sweep/*_Report.csv" \\
      --events-glob "rnd/out/sweep/*_Events_*.jsonl" \\
      --objective profit_factor --min-trades 30 \\
      --out rnd/out/sweep_summary.json
"""

from __future__ import annotations

import argparse
import csv
import glob
import math
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ANALYZE = os.path.join(REPO, "rnd/tools/analyze.py")
BACKTEST_RUNNER = os.path.join(REPO, "rnd/tools/backtest_runner.py")

OBJECTIVES = ("profit_factor", "expectancy", "win_rate", "net_profit", "sample_gate")
_SCORE_METRIC = {
    "profit_factor": "profit_factor",
    "expectancy": "expectancy",
    "win_rate": "win_rate_pct",
    "net_profit": "net_profit",
    "sample_gate": "sample_gate_pass",
}


def parse_param(value: str) -> tuple[str, list[str]]:
    """Parse 'name:v1,v2,v3' -> (name, [v1, v2, v3])."""
    if ":" not in value:
        raise SystemExit(f"--param must be name:v1,v2, got: {value}")
    name, vals = value.split(":", 1)
    name = name.strip()
    if not name:
        raise SystemExit(f"--param has empty name: {value}")
    return name, [v.strip() for v in vals.split(",") if v.strip()]


def _slug(text) -> str:
    """Filesystem-safe token derived from a param name or a value."""
    out = re.sub(r"[^A-Za-z0-9._-]+", "_", str(text))
    return out.strip("_.-") or "x"


def combo_label(combo: dict, idx: int) -> str:
    """Short, filesystem-safe label identifying a combination."""
    if not combo:
        return f"base_{idx}"
    return "_".join(f"{_slug(k)}-{_slug(v)}" for k, v in sorted(combo.items()))


def expand_grid(params: list[tuple[str, list[str]]]) -> list[dict]:
    """Cartesian product of the value lists -> ordered list of dicts."""
    if not params:
        return [{}]
    names = [p[0] for p in params]
    value_lists = [p[1] for p in params]
    return [dict(zip(names, combo)) for combo in itertools.product(*value_lists)]


# --- .set file handling ------------------------------------------------------


def parse_set_file(path):
    """Read ``Key=Value`` rows from a .set file, preserving file order.

    MT5 .set files are plain text: blank lines and lines starting with ``;``
    or ``#`` are comments and are skipped. Keys are stripped of surrounding
    whitespace; values keep their own spacing (input values are literal).
    """
    pairs = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped[0] in (";", "#"):
                continue
            key, sep, value = stripped.partition("=")
            if sep and key.strip():
                pairs.append((key.strip(), value.strip()))
    return pairs


def coerce(value) -> str:
    """Render an .set literal; control characters would break MT5's parser."""
    text = str(value)
    if any(ch in text for ch in ("\t", "\r", "\n")):
        raise SystemExit(f"invalid literal for input {text!r}")
    return text


def write_set_file(pairs, path, comment=None) -> None:
    lines = [f"; {comment}", ""] if comment else []
    lines += [
        f"{k}={coerce(v)}"
        for k, v in sorted(pairs, key=lambda kv: kv[0].lower())
    ]
    lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def combos_to_set_files(base_set, combos, out_dir):
    """One .set file per combination; return paths in grid order."""
    base_pairs = parse_set_file(base_set) if base_set else []
    os.makedirs(out_dir, exist_ok=True)
    label = os.path.basename(base_set) if base_set else "EA defaults"
    paths = []
    for i, combo in enumerate(combos):
        merged = list(base_pairs)
        for key, value in combo.items():
            replaced = False
            new_pairs = []
            for k, v in merged:
                if k.lower() == key.lower():
                    if not replaced:
                        new_pairs.append((key, coerce(value)))
                        replaced = True
                    continue
                new_pairs.append((k, v))
            if not replaced:
                new_pairs.append((key, coerce(value)))
            merged = new_pairs
        path = os.path.join(out_dir, f"set_{i:03d}_{combo_label(combo, i)}.set")
        write_set_file(
            merged, path,
            f"parameter sweep combination {i} over {label}",
        )
        paths.append(path)
    return paths


# --- report discovery --------------------------------------------------------


def find_reports(run_dir):
    """``*_Report.csv`` files a backtest run produced, sorted."""
    if not os.path.isdir(run_dir):
        return []
    return sorted(glob.glob(os.path.join(run_dir, "*_Report.csv")))


def find_events(run_dir):
    """``*_Events_*.jsonl`` files a backtest run produced, sorted."""
    if not os.path.isdir(run_dir):
        return []
    return sorted(glob.glob(os.path.join(run_dir, "*_Events_*.jsonl")))


# --- per-combination analysis ------------------------------------------------


def run_analyze(csv_path, events_path, out_dir):
    """Run analyze.py for one combination; return the summary dict or None."""
    os.makedirs(out_dir, exist_ok=True)
    cmd = [sys.executable, ANALYZE, "--csv", csv_path, "--out", out_dir]
    if events_path:
        cmd += ["--events", events_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()
        print(f"      analyze.py failed: {tail[-1] if tail else 'unknown error'}")
        return None
    summary_path = os.path.join(out_dir, "summary.json")
    if not os.path.exists(summary_path):
        return None
    with open(summary_path, encoding="utf-8") as f:
        return json.load(f)


def metrics_of(summary):
    """Metrics of the stage carrying the most trades (the stage that scores)."""
    best, best_trades = {}, -1
    for stage in (summary.get("stages", {}) or {}).values():
        m = stage.get("metrics", {})
        t = m.get("trades", 0)
        if t > best_trades:
            best_trades, best = t, m
    return best


def trade_count(summary):
    """Sum the trade counts of every stage in the summary."""
    stages = summary.get("stages", {}) or {}
    return sum(d.get("metrics", {}).get("trades", 0) for d in stages.values())


def score(summary, objective):
    """Numeric rank for a summary under `objective`."""
    value = metrics_of(summary).get(_SCORE_METRIC[objective], float("-inf"))
    if objective == "sample_gate":
        return 1.0 if value else 0.0
    return float(value) if isinstance(value, (int, float)) else float("-inf")


# --- artifacts ---------------------------------------------------------------


def write_best_inputs(combo: dict, path: str) -> None:
    """One ``Key=Value`` line per input, in MT5 .set syntax."""
    lines = [f"{k}={v}" for k, v in sorted(combo.items())]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))
    print(f"best inputs written to {path}")


def _score_cell(value) -> str:
    """Render one score cell; missing or non-finite values stay blank."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if math.isfinite(number):
        return f"{number:.4f}"
    return ""


def write_top_csv(rows: list[dict], path: str) -> None:
    """Top-N table: one row per combination, plus score and trade count."""
    if not rows:
        return
    names = list(rows[0]["combo"].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(names + ["score", "trades"])
        for r in rows:
            line = [str(r["combo"].get(k, "")) for k in names]
            line.append(_score_cell(r["score"]))
            line.append(r["trades"])
            w.writerow(line)


# --- backtest orchestration --------------------------------------------------


def run_backtest(set_path, ea, extra, combo_dir):
    """Backtest one combination; return the runner's exit code."""
    if os.path.isdir(combo_dir):
        shutil.rmtree(combo_dir, ignore_errors=True)
    os.makedirs(combo_dir, exist_ok=True)
    cmd = [sys.executable, BACKTEST_RUNNER,
           "--ea", ea, "--out", combo_dir, "--set-file", set_path]
    cmd += list(extra)
    return subprocess.run(cmd, text=True).returncode


# --- main --------------------------------------------------------------------


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--param", action="append", default=[],
                    help="EA input: value list (repeatable), e.g. InpMinPips:12,15")
    ap.add_argument("--base-set", default=None,
                    help="base .set file to overlay grid values onto (auto-run)")
    ap.add_argument("--run-backtests", action="store_true",
                    help="run Strategy Tester once per combination via backtest_runner.py")
    ap.add_argument("--ea", default=None, help="EA .mq5 path (auto-run)")
    ap.add_argument("--terminal", default=None, help="Path to terminal.exe (overrides discovery)")
    ap.add_argument("--mt5-dir", default=None, help="MT5 portable install directory")
    ap.add_argument("--symbol", default="BTCUSD", help="Symbol for backtests")
    ap.add_argument("--timeframe", default="H1", help="Timeframe for backtests")
    ap.add_argument("--backtest-from", dest="bt_from", default=None,
                    help="backtest start date (YYYY.MM.DD)")
    ap.add_argument("--backtest-to", dest="bt_to", default=None,
                    help="backtest end date (YYYY.MM.DD)")
    ap.add_argument("--deposit", type=float, default=10000.0, help="initial deposit")
    ap.add_argument("--timeout-minutes", type=int, default=20,
                    help="per-combination backtest timeout, minutes")
    ap.add_argument("--csv-glob", default="",
                    help="offline mode: report CSVs, one per combination in grid order")
    ap.add_argument("--events-glob", default="",
                    help="offline mode: JSONL event logs, matched by index")
    ap.add_argument("--set-dir", default="rnd/out/sweep_sets",
                    help="where generated .set files go (auto-run)")
    ap.add_argument("--objective", default="profit_factor",
                    help="ranking metric: " + ", ".join(OBJECTIVES))
    ap.add_argument("--min-trades", type=int, default=30,
                    help="combinations below this trade count are not ranked")
    ap.add_argument("--top", type=int, default=10, help="how many top combos to emit")
    ap.add_argument("--out", default="rnd/out/sweep_summary.json",
                    help="output JSON path (also parent of sweep_runs/)")
    args = ap.parse_args(argv)

    if args.objective not in OBJECTIVES:
        raise SystemExit(f"unknown --objective {args.objective}; "
                         f"choose from: {', '.join(OBJECTIVES)}")
    if args.run_backtests and (not args.ea or not args.mt5_dir):
        raise SystemExit("--run-backtests requires --ea and --mt5-dir "
                         "(--terminal optional)")
    if not args.run_backtests and not args.csv_glob:
        raise SystemExit("offline mode requires --csv-glob "
                         "(auto-run mode: add --run-backtests)")

    params = [parse_param(p) for p in args.param]
    combos = expand_grid(params)
    if not combos:
        raise SystemExit("no combinations: pass --param name:v1,v2")

    outdir = os.path.dirname(os.path.abspath(args.out)) or "."
    os.makedirs(outdir, exist_ok=True)
    combo_root = os.path.join(outdir, "sweep_runs")
    os.makedirs(combo_root, exist_ok=True)

    csv_files = sorted(glob.glob(args.csv_glob)) if args.csv_glob else []
    events_files = sorted(glob.glob(args.events_glob)) if args.events_glob else []

    sets = None
    runner_extra = []
    if args.run_backtests:
        sets = combos_to_set_files(args.base_set, combos,
                                   os.path.join(outdir, args.set_dir))
        runner_extra = ["--ea", args.ea,
                        "--mt5-dir", args.mt5_dir,
                        "--symbol", args.symbol, "--timeframe", args.timeframe,
                        "--deposit", str(args.deposit),
                        "--timeout-minutes", str(args.timeout_minutes)]
        if args.terminal:
            runner_extra += ["--terminal", args.terminal]
        if args.bt_from:
            runner_extra += ["--from", args.bt_from]
        if args.bt_to:
            runner_extra += ["--to", args.bt_to]

    print(f"parameter sweep: {len(combos)} combination(s), "
          f"objective={args.objective}, "
          f"mode={'backtests' if args.run_backtests else 'offline'}")

    rows = []
    for i, combo in enumerate(combos):
        label = combo_label(combo, i)
        combo_dir = os.path.join(combo_root, f"{i:03d}_{label}")
        csv_path = None
        events_path = None

        if args.run_backtests:
            rc = run_backtest(sets[i], args.ea, runner_extra, combo_dir)
            if rc != 0:
                print(f"  [{i + 1}/{len(combos)}] backtest exit {rc} for {label}, "
                      f"no report to analyse")
                continue
            reports = find_reports(combo_dir)
            csv_path = reports[0] if reports else None
            evs = find_events(combo_dir)
            if evs:
                events_path = evs[0]
        else:
            if i >= len(csv_files):
                print(f"  [{i + 1}/{len(combos)}] no CSV for {label}, skipping")
                continue
            csv_path = csv_files[i]
            if i < len(events_files):
                events_path = events_files[i]
        if csv_path is None:
            print(f"  [{i + 1}/{len(combos)}] no usable report for {label}, skipping")
            continue

        summary = run_analyze(csv_path, events_path,
                              os.path.join(combo_dir, "analysis"))
        if summary is None:
            print(f"  [{i + 1}/{len(combos)}] analyse failed for {label}, skipping")
            continue
        rows.append({
            "combo": combo,
            "score": score(summary, args.objective),
            "trades": trade_count(summary),
        })

    ranked = sorted((r for r in rows if r["trades"] >= args.min_trades),
                    key=lambda r: r["score"], reverse=True)
    top = ranked[:args.top]

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "objective": args.objective,
        "min_trades": args.min_trades,
        "combinations": len(combos),
        "evaluated": len(rows),
        "qualified": len(ranked),
        "top": top,
        "mode": "backtests" if args.run_backtests else "offline",
    }
    for r in rows:
        r["qualified"] = r in ranked
        if not math.isfinite(r["score"]):
            r["score"] = None
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str)

    top_csv = args.out.rsplit(".", 1)[0] + "_top.csv"
    write_top_csv(top, top_csv)
    if top:
        write_best_inputs(top[0]["combo"], args.out.rsplit(".", 1)[0] + "_best.txt")
    print(f"top {len(top)} written to {top_csv}")
    if top:
        print(f"best inputs written to {args.out.rsplit('.', 1)[0]}_best.txt")

    return 0


if __name__ == "__main__":
    sys.exit(main())
