#!/usr/bin/env python3
"""Headless MT5 Strategy Tester runner (tester.ini + /config: mechanism).

Drives MetaTrader 5 under Wine to run an EA in the Strategy Tester and
export the HTML report, plus the EA's own CSV report written to
Common\\Files. Exit codes:
  0 = success (at least one report produced)
  1 = ran but no report files appeared
  2 = missing prerequisites (EA/.ex5/terminal)
  3 = backtest timed out
  4 = an MT5 terminal instance is already running (single-instance install)

Mechanism (portable MT5 under Wine):
  1. Stage the compiled .ex5 into <mt5-dir>/MQL5/Experts/.
  2. Write a tester.ini next to terminal64.exe:
       [Tester]        Expert/Symbol/Period/FromDate/ToDate/Deposit/
                       Currency/Leverage/Model/ShutdownTerminal=1/
                       ReplaceReport=1/Report=<name>
       [TesterInputs]  plain Key=Value lines parsed from the .set file
  3. Launch: WINEPREFIX=<prefix> wine terminal64.exe /config:<ini>
  4. Wait for process exit (ShutdownTerminal=1) or timeout, then collect
     <mt5-dir>/<Report>.htm(l) and the EA CSV from Common\\Files.

Usage:
  python3 rnd/tools/backtest_runner.py \
      --ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 \
      --mt5-dir "$HOME/.mt5/drive_c/Program Files/MetaTrader 5" \
      --wineprefix "$HOME/.mt5" \
      --symbol BTCUSD --timeframe H1 \
      --from 2025.01.01 --to 2025.06.01 \
      --out rnd/out/backtest \
      --timeout-minutes 20

Produces:
  <out>/<EA>_Report.html   (MT5 tester HTML report)
  <out>/<EA>_Report.csv    (EA's FILE_COMMON CSV report, when emitted)

Note: run with the OS sandbox off — Wine needs the real filesystem,
display and network (symbol history download).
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

# EA writes its CSV report with FILE_COMMON. The EA names its own file
# (EzyMap_*_Report_<SYMBOL>_<YYYYMMDD>_<HHMM>.csv), so match any CSV.
COMMON_FILES_CANDIDATES = (
    "*.csv",
    "*_Report.csv",
    "*_Report_*.csv",
    "EzyMap_*Report*.csv",
)

TERMINAL_NAMES = ("terminal64.exe", "terminal.exe", "metatester64.exe")


def find_terminal(terminal: str | None, mt5_dir: str | None) -> str | None:
    if terminal and os.path.exists(terminal):
        return terminal
    if mt5_dir:
        for name in TERMINAL_NAMES:
            p = os.path.join(mt5_dir, name)
            if os.path.exists(p):
                return p
    return None


def find_common_files(wineprefix: str, mt5_dir: str | None) -> str | None:
    """Locate the Terminal Common\\Files dir the EA writes to (FILE_COMMON).

    Portable Wine prefixes put it under
    <prefix>/drive_c/users/<user>/AppData/Roaming/MetaQuotes/Terminal/Common/Files.
    """
    pattern = os.path.join(os.path.expanduser(wineprefix), "drive_c", "users", "*",
                           "AppData", "Roaming", "MetaQuotes", "Terminal",
                           "Common", "Files")
    for p in sorted(glob.glob(pattern)):
        if os.path.isdir(p):
            return p
    # Fallback: local files dir inside a portable install.
    if mt5_dir:
        p = os.path.join(mt5_dir, "MQL5", "Files")
        if os.path.isdir(p):
            return p
    return None


def to_windows_path(linux_path: str | Path, wineprefix: str) -> str:
    """Map a Linux path to the Windows view of this Wine prefix."""
    p = str(Path(linux_path).resolve())
    prefix = str(Path(os.path.expanduser(wineprefix)).resolve())
    drive_c = os.path.join(prefix, "drive_c")
    if p.startswith(drive_c + os.sep):
        return "C:" + p[len(drive_c):].replace("/", "\\")
    return "Z:\\" + p.replace("/", "\\")


def parse_set_inputs(set_path: Path) -> dict[str, str]:
    """Parse an MT5 .set file into plain Key=Value inputs.

    .set lines look like ``InpFoo=12||0||1||20||Y`` (value||start||step||
    stop||optimize-flag); the tester ini wants just ``InpFoo=12``.
    """
    inputs: dict[str, str] = {}
    raw = set_path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="ignore")
    else:
        text = raw.decode("utf-8", errors="ignore")
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line or line.startswith(";") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        inputs[key.strip()] = val.split("|", 1)[0].strip()
    return inputs


def write_tester_ini(mt5_dir: Path, args, ea_stem: str,
                     inputs: dict[str, str]) -> Path:
    ini_path = mt5_dir / "_agent_tester.ini"
    deposit = int(args.deposit) if float(args.deposit).is_integer() \
        else args.deposit
    lines = [
        "[Tester]",
        f"Expert={ea_stem}.ex5",
        f"Symbol={args.symbol}",
        f"Period={args.timeframe}",
        f"FromDate={args.from_date}",
        f"ToDate={args.to_date}",
        f"Deposit={deposit}",
        f"Currency={args.currency}",
        f"Leverage={args.leverage}",
        f"Model={args.model}",
        "Delay=45",
        "Optimization=0",
        "Visual=0",
        "ReplaceReport=1",
        "ShutdownTerminal=1",
        f"Report={args.report_name}",
    ]
    if inputs:
        lines.append("")
        lines.append("[TesterInputs]")
        lines.extend(f"{k}={v}" for k, v in inputs.items())
    ini_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return ini_path


def clear_previous_reports(mt5_dir: Path, common_files: str | None,
                           report_name: str) -> None:
    pats = [os.path.join(str(mt5_dir), report_name + "*.htm*")]
    if common_files:
        pats += [os.path.join(common_files, p)
                 for p in COMMON_FILES_CANDIDATES]
    for pat in pats:
        for old in glob.glob(pat):
            try:
                os.unlink(old)
            except OSError:
                pass


def terminal_already_running() -> bool:
    try:
        r = subprocess.run(["pgrep", "-f", "terminal64.exe"],
                           capture_output=True, text=True)
        return r.returncode == 0
    except OSError:
        return False


def run_backtest(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ea", required=True, help="Path to .mq5 source (compiled .ex5 used)")
    ap.add_argument("--terminal", help="Path to MT5 terminal exe under Wine "
                                       "(default: auto-detect terminal64.exe in --mt5-dir)")
    ap.add_argument("--mt5-dir", required=True, help="MT5 portable install directory (Linux path)")
    ap.add_argument("--wineprefix", default="~/.mt5", help="Wine prefix (default ~/.mt5)")
    ap.add_argument("--wine", default="wine", help="Wine binary (default wine)")
    ap.add_argument("--symbol", default="BTCUSD", help="Symbol to backtest")
    ap.add_argument("--timeframe", default="H1", help="Timeframe (M1,M5,H1,H4,D1,...)")
    ap.add_argument("--from", dest="from_date", default="2025.01.01", help="From date YYYY.MM.DD")
    ap.add_argument("--to", dest="to_date", default="2025.06.01", help="To date YYYY.MM.DD")
    ap.add_argument("--deposit", type=float, default=10000, help="Initial deposit")
    ap.add_argument("--currency", default="USD", help="Deposit currency")
    ap.add_argument("--leverage", default="1:100", help="Leverage, e.g. 1:100")
    ap.add_argument("--model", default="1",
                    help="Tick model: 0 every tick, 1 1-min OHLC, 2 open prices 1-min, "
                         "3 open prices only, 4 math (default 1)")
    ap.add_argument("--report-name", default=None,
                    help="Tester report base name (default <EA>_Report)")
    ap.add_argument("--set-file", help="Optional .set file with EA inputs "
                                       "(written as a [TesterInputs] section)")
    ap.add_argument("--common-files", help="Override Common\\Files dir (default auto-detect)")
    ap.add_argument("--out", default="rnd/out/backtest", help="Output directory for reports")
    ap.add_argument("--timeout-minutes", type=int, default=20, help="Backtest timeout")
    args = ap.parse_args(argv)

    if args.report_name is None:
        args.report_name = Path(args.ea).stem + "_Report"

    ea_path = Path(args.ea)
    if not ea_path.exists():
        print(f"EA source not found: {ea_path}", file=sys.stderr)
        return 2
    ex5_path = ea_path.with_suffix(".ex5")
    ea_stem = ea_path.stem

    mt5_dir = Path(args.mt5_dir).expanduser()
    if not mt5_dir.is_dir():
        print(f"MT5 dir not found: {mt5_dir}", file=sys.stderr)
        return 2
    terminal = find_terminal(args.terminal, str(mt5_dir))
    if terminal is None:
        print(f"No terminal64.exe/terminal.exe in {mt5_dir}. Skipping.", file=sys.stderr)
        return 2

    common_files = args.common_files if args.common_files and os.path.isdir(args.common_files) \
        else find_common_files(args.wineprefix, str(mt5_dir))
    if common_files:
        print(f"Common Files: {common_files}")
    else:
        print("Common Files dir not found — EA CSV report won't be collected "
              "(HTML report still works).", file=sys.stderr)

    # Stage the compiled EA into the MT5 Experts folder.
    experts_dir = mt5_dir / "MQL5" / "Experts"
    experts_dir.mkdir(parents=True, exist_ok=True)
    if not ex5_path.exists():
        print(f"Compiled .ex5 not found: {ex5_path}. "
              "Run the MetaEditor compile step first.", file=sys.stderr)
        return 2
    dst = experts_dir / ex5_path.name
    if ex5_path.resolve() != dst.resolve():
        shutil.copy2(ex5_path, dst)
        print(f"Staged {ex5_path.name} into {experts_dir}")
    else:
        print(f"{ex5_path.name} already staged in {experts_dir}")

    # Parse the optional .set file into tester inputs.
    inputs: dict[str, str] = {}
    if args.set_file:
        set_path = Path(args.set_file)
        if not set_path.exists():
            print(f"Set file not found: {set_path}", file=sys.stderr)
            return 2
        inputs = parse_set_inputs(set_path)
        print(f"Parsed {len(inputs)} inputs from {set_path.name}")

    # Single-instance guard: a running terminal would swallow the launch.
    if terminal_already_running():
        print("An MT5 terminal64.exe instance is already running. "
              "Close it first (the tester needs its own launch).",
              file=sys.stderr)
        return 4

    clear_previous_reports(mt5_dir, common_files, args.report_name)

    ini_path = write_tester_ini(mt5_dir, args, ea_stem, inputs)
    ini_win = to_windows_path(ini_path, args.wineprefix)
    exe_win = to_windows_path(terminal, args.wineprefix)

    wine_cmd = [args.wine, exe_win, f"/config:{ini_win}"]
    env = dict(os.environ)
    env["WINEPREFIX"] = os.path.expanduser(args.wineprefix)
    print(f"Launching: {' '.join(wine_cmd)}  (cwd={mt5_dir})")
    # Send Wine's chatter to a log file, never a pipe: a PIPE nobody drains
    # fills at 64 KB and blocks the terminal before the tester ever runs.
    out_dir_early = Path(args.out)
    out_dir_early.mkdir(parents=True, exist_ok=True)
    wine_log = out_dir_early / "wine.log"
    log_fh = open(wine_log, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(wine_cmd, cwd=str(mt5_dir), env=env,
                            stdout=log_fh, stderr=subprocess.STDOUT,
                            text=True, start_new_session=True)

    def report_written() -> bool:
        return bool(glob.glob(os.path.join(str(mt5_dir),
                                           args.report_name + "*.htm*")))

    status = 0
    deadline = time.time() + args.timeout_minutes * 60
    heartbeat = time.time() + 30
    try:
        while time.time() < deadline and proc.poll() is None:
            # ShutdownTerminal is unreliable under Wine (the launcher often
            # lingers), so the report appearing is the real completion signal.
            if report_written():
                print("Tester report written — MT5 finished.", flush=True)
                time.sleep(5.0)  # grace period for the Common\Files CSV flush
                break
            if time.time() > heartbeat:
                print(f"... tester still running "
                      f"({int(deadline - time.time())}s left)", flush=True)
                heartbeat = time.time() + 30
            time.sleep(3.0)

        if proc.poll() is None and not report_written():
            print("Backtest timed out — terminating MT5.", file=sys.stderr)
            status = 3
        if proc.poll() is None:
            # Kill the whole session: wineserver keeps the launcher alive
            # even after the terminal itself has shut down.
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                proc.wait(timeout=15)
            except (subprocess.TimeoutExpired, ProcessLookupError, OSError):
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    proc.kill()
    finally:
        if proc.poll() is None:
            proc.kill()
        log_fh.close()

    try:
        tail = wine_log.read_text(encoding="utf-8", errors="replace")[-2000:]
        if tail.strip():
            print("Wine/MT5 output (tail):\n" + tail)
    except OSError:
        pass

    # Collect outputs: MT5 HTML report next to the terminal + EA CSV in
    # Common\Files. Give slow flushes a short grace period.
    html_matches: list[str] = []
    csv_matches: list[str] = []
    for _ in range(3):
        html_matches = sorted(glob.glob(os.path.join(
            str(mt5_dir), args.report_name + "*.htm*")))
        csv_matches = []
        if common_files:
            for pat in COMMON_FILES_CANDIDATES:
                csv_matches.extend(glob.glob(os.path.join(common_files, pat)))
        if html_matches or csv_matches:
            break
        time.sleep(2.0)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    if html_matches:
        dst_html = out_dir / f"{ea_stem}_Report.html"
        shutil.copy2(html_matches[0], dst_html)
        copied.append(dst_html)
    if csv_matches:
        dst_csv = out_dir / f"{ea_stem}_Report.csv"
        shutil.copy2(sorted(csv_matches)[0], dst_csv)
        copied.append(dst_csv)

    if not copied:
        print("No backtest report files produced.", file=sys.stderr)
        return status or 1

    print("Backtest complete. Reports:")
    for p in copied:
        print(f"  {p}")
    return status


if __name__ == "__main__":
    sys.exit(run_backtest())
