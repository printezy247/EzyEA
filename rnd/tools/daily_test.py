#!/usr/bin/env python3
"""Daily backtest harness for the EzyMap V5 grid EA on BTCUSD.sc.

Runs one single-day backtest per date, then reports the throughput KPIs
that drive maker-grid development: round-trip TRADES per day and LOTS
traded per day (plus PnL as the quality check).

Usage:
  python3 rnd/tools/daily_test.py 2026-12-07 2026-12-08 ...

The MCP token is found by mt5_mcp.py (MT5_MCP_TOKEN or the private file).
"""
import sys, os, json, pathlib, time, datetime as dt
from mt5_mcp import Client

# Test-account deposit. Default 10000 USD; override with MT5_TEST_DEPOSIT.
# The tester cannot use "USC" as deposit currency (it downloads the missing
# USDUSC conversion pair and aborts), so a cent-account target is expressed
# as its USD equivalent: 500 USC = 5.00 USD.
DEPOSIT = float(os.environ.get("MT5_TEST_DEPOSIT", "10000"))

EX5 = r"C:\Program Files\MetaTrader 5\MQL5\Experts\EzyMap_V5_100_BTCUSD_SC_GRID.ex5"
CFG = r"C:\Program Files\MetaTrader 5\MQL5\Profiles\Tester\EzyMap_V5_100_grid.ini"
SET = r"C:\Program Files\MetaTrader 5\MQL5\Profiles\Tester\EzyMap_V5_100_grid.set"

# Common/Files location where the tester agent writes the EA's CSV (Wine).
COMMON = pathlib.Path.home() / ".mt5/drive_c/users/jack/AppData/Roaming/MetaQuotes/Terminal/Common/Files"

# Margin-aware sizing defaults (cent-native): auto-spread free margin.
# InpLotPerLevel=0 -> spread affordable margin across the lattice.
PARAMS = [
    "InpLevelsPerSide=50",
    "InpGridStepATRMult=0.15",
    "InpBandHalfRangeATR=18.0",
    "InpLotPerLevel=0.0",
    "InpAnchorPeriod=100",
    "InpATRPeriod=14",
    "InpUseTrendPause=false",
    "InpFastMAPeriod=20",
    "InpSlowMAPeriod=50",
    "InpFlattenOnTrend=false",
    "InpMaxLongLots=0.0",
    "InpMaxShortLots=0.0",
    "InpUseMarginSizing=true",
    "InpGridMarginUtilPct=95.0",
    "InpMaxLotPerLevel=0.0",
    "InpUseSpreadGate=false",
    "InpMaxSpreadPoints=5000",
    "InpUseCostGate=false",
    "InpMinStepOverCost=2.0",
    "InpCostSlippagePoints=100",
]


def _text(res):
    txt = ""
    for cc in res.get("result", {}).get("content", []):
        if cc.get("type") == "text":
            txt += cc.get("text", "")
    return txt


def find_csv(day):
    """Locate the EA's deal CSV for a given backtest start day."""
    prefix = f"EzyMap_V5_100_GRID_Report_BTCUSD.sc_{day.replace('-', '')}_0000.csv"
    p = COMMON / prefix
    return p if p.exists() else None


def sum_lots(csv_path):
    """Sum EntryLots over all closing-deal rows."""
    total = 0.0
    n = 0
    with open(csv_path, "r", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if i == 0:
                continue
            parts = line.strip().split(",")
            if len(parts) < 4:
                continue
            try:
                total += float(parts[3])  # EntryLots
                n += 1
            except ValueError:
                continue
    return total, n


def run_day(c, day):
    day_dt = dt.datetime.strptime(day, "%Y-%m-%d")
    nxt = day_dt + dt.timedelta(days=1)
    frm = day_dt.strftime("%Y-%m-%dT00:00:00")
    to = nxt.strftime("%Y-%m-%dT00:00:00")

    r = c.tool("tester_prepare_config", {
        "mql5_program_path": EX5, "output_path": CFG,
        "symbol": "BTCUSD.sc", "timeframe": "M5", "model": "every tick",
        "from_date": frm, "to_date": to,
        "deposit": DEPOSIT, "deposit_currency": "USD", "leverage": 100,
        "optimization": False,
    })
    txt = _text(r)
    try:
        obj = json.loads(txt)
        if not obj.get("ok"):
            print(f"  !! config failed: {txt[:120]}")
            return None
    except Exception:
        print(f"  !! config parse err: {txt[:120]}")
        return None

    r = c.tool("tester_run_backtest", {
        "config_path": CFG, "inputs_path": SET, "wait": True, "timeout_sec": 300})
    txt = _text(r)
    try:
        obj = json.loads(txt)
        run_id = obj.get("run_id")
    except Exception:
        run_id = None
    if not run_id:
        print(f"  !! run failed: {txt[:200]}")
        return None

    r = c.tool("tester_get_report", {"run_id": run_id, "file_format": "json"})
    report = _text(r)
    try:
        rep = json.loads(report)
    except Exception:
        rep = {}
    if not rep or "profit" not in rep:
        print(f"  !! no report for {day}: {report[:120]}")
        return None

    lots, rows = 0.0, 0
    csvp = find_csv(day)
    if csvp:
        lots, rows = sum_lots(csvp)
    else:
        # fall back: lots = trades * min lot when CSV missing
        lots = rep.get("trades", 0) * 0.01

    trades = rep.get("trades", 0)
    wins = rep.get("profit_trades", 0)
    wr = (wins / trades * 100.0) if trades else 0.0
    return {
        "day": day, "run_id": run_id,
        "trades": trades, "lots": round(lots, 4),
        "profit": round(rep.get("profit", 0.0), 2),
        "pf": round(rep.get("profit_factor", 0.0), 3),
        "win_rate": round(wr, 1),
        "max_dd": round(rep.get("drawdown_percent_balance", 0.0), 2),
    }


def main():
    days = sys.argv[1:]
    if not days:
        print("usage: python3 daily_test.py YYYY-MM-DD [YYYY-MM-DD ...]")
        return
    c = Client()
    c.init()
    # prepare inputs once
    r = c.tool("tester_prepare_inputs", {
        "mql5_program_path": EX5, "parameters": PARAMS, "output_path": SET})
    print("inputs:", _text(r)[:80])

    results = []
    for day in days:
        t0 = time.time()
        print(f"== {day} ==", flush=True)
        res = run_day(c, day)
        dt_s = time.time() - t0
        if res:
            res["seconds"] = round(dt_s, 1)
            results.append(res)
            print(f"   trades={res['trades']}  lots={res['lots']}  "
                  f"profit={res['profit']}  pf={res['pf']}  wr={res['win_rate']}%  "
                  f"dd={res['max_dd']}%  ({res['seconds']}s)", flush=True)
        else:
            print(f"   FAILED after {dt_s:.0f}s", flush=True)

    # summary
    if results:
        tot_trades = sum(r["trades"] for r in results)
        tot_lots = sum(r["lots"] for r in results)
        tot_profit = sum(r["profit"] for r in results)
        n = len(results)
        print("\n=== WEEK SUMMARY ===")
        print(f"days={n}  trades={tot_trades}  lots={round(tot_lots,4)}  "
              f"profit={round(tot_profit,2)}")
        print(f"per-day avg: trades={tot_trades/n:.0f}  "
              f"lots={tot_lots/n:.4f}  profit={tot_profit/n:.2f}")
        out = pathlib.Path('/tmp/opencode/daily_baseline.json')
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
