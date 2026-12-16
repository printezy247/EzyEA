#!/usr/bin/env python3
"""Post-build performance review gate for any MT5 EA.

Runs analyze.py over the given CSV/events/normalized inputs, prints the
machine-readable summary, then pauses and asks the human to review before
returning an exit code the CI / caller can act on.

Exit codes:
  0 = human confirmed review (typed 'y'/'yes')
  1 = human declined or no data / error
  2 = usage error
  3 = PyMtApi5-style degrade (not applicable here; reserved)

Usage:
  python3 rnd/tools/review_gate.py \
      --csv report.csv \
      --events events.jsonl \
      --out rnd/out \
      --ea-name "EzyMap V3.190 BTCUSD" \
      --prompt "Review this build?"

If stdin is not a TTY (CI / non-interactive), the gate prints the summary and
exits 1 so an automation can capture it for a human review step instead of
blocking forever.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))


def run_analyze(args) -> dict:
    cmd = [sys.executable, os.path.join(TOOLS, "analyze.py")]
    if args.csv:
        cmd += ["--csv"] + args.csv
    if args.events:
        cmd += ["--events"] + args.events
    if args.normalized:
        cmd += ["--normalized"] + args.normalized
    cmd += ["--out", args.out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("analyze.py failed:", file=sys.stderr)
        print(r.stderr, file=sys.stderr)
        sys.exit(r.returncode)
    summary_path = os.path.join(args.out, "summary.json")
    with open(summary_path, encoding="utf-8") as f:
        return json.load(f)


def print_summary(summary: dict, ea_name: str, out: str) -> None:
    stages = summary.get("stages", {}) or {}
    events = summary.get("events")
    print("=" * 60)
    print(f"PERFORMANCE REVIEW — {ea_name}")
    print(f"generated at: {summary.get('generated_at')}")
    print("-" * 60)
    if not stages:
        print("No trade stages found.")
    for name, d in stages.items():
        m = d.get("metrics", {})
        print(f"Stage: {name}")
        print(f"  trades={m.get('trades')}  win_rate={m.get('win_rate_pct')}%  "
              f"net={m.get('net_profit')}  pf={m.get('profit_factor')}  "
              f"expectancy={m.get('expectancy')}  maxDD={m.get('max_drawdown')}  "
              f"sample_gate={'PASS' if m.get('sample_gate_pass') else 'FAIL'}  "
              f"verdict={m.get('verdict')}")
    if events:
        print("-" * 60)
        print(f"Events: {events.get('total_events')} total")
        for code, count in sorted((events.get("by_code") or {}).items()):
            print(f"  {code}: {count}")
    print("=" * 60)
    print(f"Dashboard: {out}/dashboard.html")
    print(f"Summary:   {out}/summary.json")


def confirm_review(prompt: str, non_interactive: bool) -> bool:
    if non_interactive:
        print(f"[review gate] non-interactive: {prompt}")
        print("[review gate] exiting 1 — capture summary.json/dashboard.html for human review")
        return False
    try:
        answer = input(f"\n{prompt} (y/n): ").strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", nargs="*", default=[], help="EA CSV reports")
    ap.add_argument("--events", nargs="*", default=[], help="EA JSONL event logs")
    ap.add_argument("--normalized", nargs="*", default=[], help="normalized JSON from ingest_mt5.py")
    ap.add_argument("--out", default="rnd/out", help="output directory")
    ap.add_argument("--ea-name", default="EA", help="display name for the review header")
    ap.add_argument("--prompt", default="Review this EA build?",
                    help="confirmation prompt shown to the human")
    ap.add_argument("--no-input", action="store_true",
                    help="non-interactive: print summary and exit 1 without prompting")
    args = ap.parse_args(argv)

    summary = run_analyze(args)
    print_summary(summary, args.ea_name, args.out)

    if not confirm_review(args.prompt, args.no_input):
        return 1
    print("[review gate] review confirmed — build approved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
