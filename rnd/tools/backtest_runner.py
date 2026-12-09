#!/usr/bin/env python3
"""Headless MT5 Strategy Tester runner for CI backtest automation.

Drives MetaTrader 5 under Wine to run an EA in the Strategy Tester and
export the CSV/HTML report. Best-effort: MT5 headless automation is
fragile, so this degrades cleanly (exit code 2 if Wine/terminal missing,
exit code 3 if backtest times out, exit code 0 on success).

Prerequisites (on the machine running CI, e.g. the Wine docker image):
  * Wine installed
  * MT5 terminal portable directory containing terminal.exe
  * The EA already compiled to .ex5 (real MetaEditor compile step runs first)

Usage:
  python3 rnd/tools/backtest_runner.py \
      --ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 \
      --terminal /opt/mt5/terminal.exe \
      --mt5-dir /opt/mt5 \
      --symbol BTCUSD --timeframe H1 \
      --from 2025.01.01 --to 2025.06.01 \
      --out rnd/out/backtest \
      --timeout-minutes 20

Produces:
  <out>/<EA>_Report.csv          (EA's WriteEzyMapBacktestReport output)
  <out>/<EA>_Report.html         (MT5 tester HTML report, if exported)

The EA must call WriteEzyMapBacktestReport() in OnDeinit() or tester stop
so the CSV appears in Common\\Files. The MT5 tester HTML report is copied
from the tester/reports folder after the run.
"""
from __future__ import annotations

import argparse
import glob
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

# Files the EA writes into Common\\Files during/after a tester run.
COMMON_FILES_CANDIDATES = (
    "*_Report.csv",
    "*_Report_*.csv",
    "EzyMap_*Report*.csv",
)

MT5_TESTER_REPORT_GLOBS = (
    "MQL5/Files/*_Report.html",
    "MQL5/Files/*Report*.html",
    "tester/reports/*.html",
    "reports/*.html",
)


def iso_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_terminal(terminal: str | None, mt5_dir: str | None) -> str | None:
    if terminal and os.path.exists(terminal):
        return terminal
    if mt5_dir:
        for p in (os.path.join(mt5_dir, "terminal.exe"),
                  os.path.join(mt5_dir, "Terminal", "terminal.exe")):
            if os.path.exists(p):
                return p
    return None


def wait_for_files(globs: list[str], root: str, timeout_s: float,
                   poll_s: float = 2.0) -> list[str]:
    """Poll root for files matching any glob; return first match list."""
    deadline = time.time() + timeout_s
    found: list[str] = []
    while time.time() < deadline and not found:
        for g in globs:
            found = glob.glob(os.path.join(root, g))
            if found:
                return found
        time.sleep(poll_s)
    return found


def run_backtest(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ea", required=True, help="Path to .mq5 source (compiled .ex5 used)")
    ap.add_argument("--terminal", help="Path to MT5 terminal.exe under Wine")
    ap.add_argument("--mt5-dir", required=True, help="MT5 portable install directory")
    ap.add_argument("--symbol", default="BTCUSD", help="Symbol to backtest")
    ap.add_argument("--timeframe", default="H1", help="Timeframe (M1,M5,H1,H4,D1,...)")
    ap.add_argument("--from", dest="from_date", default="2025.01.01", help="From date YYYY.MM.DD")
    ap.add_argument("--to", dest="to_date", default="2025.06.01", help="To date YYYY.MM.DD")
    ap.add_argument("--deposit", type=float, default=10000, help="Initial deposit")
    ap.add_argument("--out", default="rnd/out/backtest", help="Output directory for reports")
    ap.add_argument("--timeout-minutes", type=int, default=20, help="Backtest timeout")
    ap.add_argument("--set-file", help="Optional .set file with EA inputs")
    args = ap.parse_args(argv)

    ea_path = Path(args.ea)
    if not ea_path.exists():
        print(f"EA source not found: {ea_path}", file=sys.stderr)
        return 2
    ex5_path = ea_path.with_suffix(".ex5")
    ea_stem = ea_path.stem

    terminal = find_terminal(args.terminal, args.mt5_dir)
    if terminal is None:
        print("MT5 terminal.exe not found (--terminal or --mt5-dir). "
              "Skipping backtest automation.", file=sys.stderr)
        return 2

    mt5_dir = Path(args.mt5_dir)
    common_files = mt5_dir / "MQL5" / "Files"
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Stage the compiled EA into the MT5 Experts folder.
    experts_dir = mt5_dir / "MQL5" / "Experts"
    experts_dir.mkdir(parents=True, exist_ok=True)
    if ex5_path.exists():
        dst = experts_dir / ex5_path.name
        if ex5_path.resolve() != dst.resolve():
            shutil.copy2(ex5_path, dst)
            print(f"Staged {ex5_path.name} into {experts_dir}")
        else:
            print(f"{ex5_path.name} already staged in {experts_dir}")
    else:
        print(f"Compiled .ex5 not found: {ex5_path}. "
              "Run the MetaEditor compile step first.", file=sys.stderr)
        return 2

    # Optional .set file staging.
    set_arg = ""
    if args.set_file:
        set_path = Path(args.set_file)
        if set_path.exists():
            dst_set = experts_dir / set_path.name
            if set_path.resolve() != dst_set.resolve():
                shutil.copy2(set_path, dst_set)
            set_arg = f"/set:{set_path.name}"
        else:
            print(f"Set file not found: {set_path}", file=sys.stderr)
            return 2

    # Clear previous Common\\Files reports so we detect fresh ones.
    for pat in COMMON_FILES_CANDIDATES:
        for old in common_files.glob(pat):
            try:
                old.unlink()
            except OSError:
                pass

    # Launch MT5 terminal under Wine with the tester configured via a
    # portable ini. MT5 CLI: terminal.exe /config:<ini> or direct expert load.
    # We use a minimal approach: launch terminal and rely on an attached
    # tester script / the EA's OnTester/OnDeinit to write reports.
    # NOTE: Full unattended Strategy Tester automation via Wine CLI is
    # broker/terminal-version dependent. We launch and poll for outputs.
    wine_cmd = ["wine", terminal]
    # Common MT5 silent/automation switches (best effort, version dependent):
    wine_cmd += [
        f"/symbol:{args.symbol}",
        f"/timeframe:{args.timeframe}",
        f"/from:{args.from_date}",
        f"/to:{args.to_date}",
        f"/deposit:{args.deposit}",
    ]
    if set_arg:
        wine_cmd.append(set_arg)
    wine_cmd += [f"/expert:{ea_stem}"]

    print(f"Launching MT5 backtest: {' '.join(wine_cmd)}")
    proc = subprocess.Popen(wine_cmd, cwd=str(mt5_dir),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)

    deadline = time.time() + args.timeout_minutes * 60
    status = 0
    try:
        # Poll for report files while the process runs.
        while time.time() < deadline:
            if proc.poll() is not None:
                # Process exited.
                break
            # Check Common\\Files for EA-written CSV report.
            csv_matches = []
            for pat in COMMON_FILES_CANDIDATES:
                csv_matches.extend(common_files.glob(pat))
            if csv_matches:
                print(f"Detected EA report(s): {[p.name for p in csv_matches]}")
                break
            time.sleep(3.0)

        # Give MT5 a short grace to flush files.
        time.sleep(5.0)

        if proc.poll() is None:
            print("Backtest still running — sending termination signal.")
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                status = 3  # timeout
                print("Backtest timed out.", file=sys.stderr)

        # Capture any stdout for diagnostics.
        try:
            out, _ = proc.communicate(timeout=5)
            if out:
                print("MT5 output:\n" + out[-4000:])
        except subprocess.TimeoutExpired:
            proc.kill()

    finally:
        if proc.poll() is None:
            proc.kill()

    # Collect outputs: EA CSV from Common\\Files + MT5 HTML tester report.
    csv_matches = []
    for pat in COMMON_FILES_CANDIDATES:
        csv_matches.extend(common_files.glob(pat))
    html_matches = wait_for_files(list(MT5_TESTER_REPORT_GLOBS), str(mt5_dir), 5.0)

    copied = []
    for src in csv_matches:
        dst = out_dir / f"{ea_stem}_Report.csv"
        shutil.copy2(src, dst)
        copied.append(dst)
    for src in html_matches:
        dst = out_dir / f"{ea_stem}_Report.html"
        shutil.copy2(src, dst)
        copied.append(dst)

    if not copied:
        print("No backtest report files produced.", file=sys.stderr)
        return status or 1

    print("Backtest complete. Reports:")
    for p in copied:
        print(f"  {p}")
    return status


if __name__ == "__main__":
    sys.exit(run_backtest())
