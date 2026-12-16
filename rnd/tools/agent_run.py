#!/usr/bin/env python3
"""Agent one-shot: compile → backtest → ingest → analyze → review.

Runs the whole EA review loop headless so no human has to open the MT5
app. Steps (each printed as it runs, exit codes propagate):

  1. compile  — MetaEditor64.exe under Wine (AGENTS.md §11 Method 1)
  2. backtest — rnd/tools/backtest_runner.py (tester.ini + /config:)
  3. ingest   — rnd/tools/ingest_mt5.py (tester HTML → normalized JSON)
  4. analyze  — rnd/tools/analyze.py (dashboard.html + summary.json)
  5. review   — rnd/tools/review_gate.py --no-input (never blocks)

Usage:
  python3 rnd/tools/agent_run.py \
      --ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 \
      --from 2026.12.09 --to 2026.12.14 \
      --symbol BTCUSD --timeframe H1 --deposit 10000

Exit codes (what the agent should act on):
  0 = full loop OK — read <out>/summary.json and act on the verdict
  2 = prerequisites missing (Wine/MT5/EA)
  3 = backtest timed out
  4 = an MT5 terminal instance was already running
  5 = compile failed (read the MetaEditor .log)
  6 = backtest produced no reports
  7 = ingest/analyze/review failed after a successful backtest

Note: run with the OS sandbox off — Wine needs the real filesystem,
display and network.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "rnd" / "tools"

DEFAULT_MT5_DIR = "~/.mt5/drive_c/Program Files/MetaTrader 5"
DEFAULT_WINEPREFIX = "~/.mt5"


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print(f"+ {' '.join(str(c) for c in cmd)}", flush=True)
    return subprocess.run([str(c) for c in cmd], text=True, **kw)


def step_compile(args) -> int:
    ea = Path(args.ea)
    mt5_dir = Path(args.mt5_dir).expanduser()
    editor = mt5_dir / "MetaEditor64.exe"
    if not editor.exists():
        print(f"MetaEditor not found: {editor}", file=sys.stderr)
        return 2

    stage = Path(args.stage_dir)
    stage.mkdir(parents=True, exist_ok=True)
    staged_mq5 = stage / ea.name
    staged_mq5.write_bytes(ea.read_bytes())

    # Map the staged Linux path into the Wine prefix's Windows view.
    prefix = Path(args.wineprefix).expanduser().resolve()
    drive_c = str(prefix / "drive_c")
    p = str(staged_mq5.resolve())
    if p.startswith(drive_c + os.sep):
        win_path = "C:" + p[len(drive_c):].replace("/", "\\")
    else:
        win_path = "Z:\\" + p.replace("/", "\\")

    env = dict(os.environ)
    env["WINEPREFIX"] = str(prefix)
    sh(["timeout", str(args.compile_timeout), "wine", str(editor),
        f"/compile:{win_path}", "/log"],
       cwd=str(stage), env=env)

    log = staged_mq5.with_suffix(".log")
    ex5 = staged_mq5.with_suffix(".ex5")
    if log.exists():
        text = log.read_text(encoding="utf-16", errors="ignore")
        tail = [l for l in text.splitlines() if l.strip()][-2:]
        for line in tail:
            print(f"  | {line.strip()}")
    if not ex5.exists():
        print("Compile failed — no .ex5 produced.", file=sys.stderr)
        return 5
    # Stage the .ex5 next to the source (backtest_runner expects it there).
    dst = ea.with_suffix(".ex5")
    dst.write_bytes(ex5.read_bytes())
    print(f"Compiled OK: {dst}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ea", default="src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5")
    ap.add_argument("--mt5-dir", default=DEFAULT_MT5_DIR)
    ap.add_argument("--wineprefix", default=DEFAULT_WINEPREFIX)
    ap.add_argument("--symbol", default="BTCUSD")
    ap.add_argument("--timeframe", default="H1")
    ap.add_argument("--from", dest="from_date", default="2026.12.09")
    ap.add_argument("--to", dest="to_date", default="2026.12.14")
    ap.add_argument("--deposit", type=float, default=10000)
    ap.add_argument("--set-file", default=None)
    ap.add_argument("--out", default="rnd/out/agent")
    ap.add_argument("--stage-dir", default=None,
                    help="scratch dir for compile staging (default $TMPDIR/agent_run)")
    ap.add_argument("--compile-timeout", type=int, default=150)
    ap.add_argument("--timeout-minutes", type=int, default=12)
    ap.add_argument("--skip-compile", action="store_true")
    args = ap.parse_args(argv)

    if args.stage_dir is None:
        args.stage_dir = os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                      "agent_run")
    args.mt5_dir = str(Path(args.mt5_dir).expanduser())
    args.wineprefix = str(Path(args.wineprefix).expanduser())

    ea = Path(args.ea)
    if not ea.exists():
        print(f"EA not found: {ea}", file=sys.stderr)
        return 2
    ea_name = ea.stem

    out = Path(args.out)
    bt_dir = out / "backtest"
    out.mkdir(parents=True, exist_ok=True)

    # 1. compile
    if not args.skip_compile:
        rc = step_compile(args)
        if rc:
            return rc

    # 2. backtest
    bt_cmd = [sys.executable, str(TOOLS / "backtest_runner.py"),
              "--ea", str(ea), "--mt5-dir", args.mt5_dir,
              "--wineprefix", args.wineprefix,
              "--symbol", args.symbol, "--timeframe", args.timeframe,
              "--from", args.from_date, "--to", args.to_date,
              "--deposit", str(args.deposit),
              "--out", str(bt_dir),
              "--timeout-minutes", str(args.timeout_minutes)]
    if args.set_file:
        bt_cmd += ["--set-file", args.set_file]
    r = sh(bt_cmd)
    if r.returncode:
        print(f"Backtest failed with exit {r.returncode}.", file=sys.stderr)
        return r.returncode

    # 3+4. ingest the tester HTML report, then analyze everything.
    html = bt_dir / f"{ea_name}_Report.html"
    csv = bt_dir / f"{ea_name}_Report.csv"
    normalized = out / "stage0.json" if html.exists() else None
    if normalized:
        r = sh([sys.executable, str(TOOLS / "ingest_mt5.py"), str(html),
                "-o", str(normalized)])
        if r.returncode:
            print("ingest_mt5 failed.", file=sys.stderr)
            return 7

    an_cmd = [sys.executable, str(TOOLS / "analyze.py"),
              "--out", str(out),
              "--title", f"{ea_name} — {args.symbol} {args.timeframe} "
                         f"{args.from_date} to {args.to_date}",
              "--ea-name", ea_name]
    if csv.exists():
        an_cmd += ["--csv", str(csv)]
    if normalized:
        an_cmd += ["--normalized", str(normalized)]
    r = sh(an_cmd)
    if r.returncode:
        print("analyze failed.", file=sys.stderr)
        return 7

    # 5. review gate (non-blocking; prints the verdict summary)
    rg_cmd = [sys.executable, str(TOOLS / "review_gate.py"),
              "--out", str(out), "--ea-name", ea_name, "--no-input"]
    if csv.exists():
        rg_cmd += ["--csv", str(csv)]
    if normalized:
        rg_cmd += ["--normalized", str(normalized)]
    r = sh(rg_cmd)
    # review_gate exits 1 in --no-input mode by design (never blocks);
    # treat its output as data, not failure.
    if r.returncode not in (0, 1):
        print(f"review_gate failed with exit {r.returncode}.", file=sys.stderr)
        return 7

    print(f"\nAgent loop complete. Review outputs in {out}:")
    print(f"  {out}/dashboard.html")
    print(f"  {out}/summary.json")
    print("Read summary.json, then act on the verdict.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
