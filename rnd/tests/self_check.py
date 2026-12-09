#!/usr/bin/env python3
"""Self-check for rnd tooling. No frameworks: asserts + temp files."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "tools"))

# Imported for the top-CSV regression check below; the module has no side effects.
sys.path.insert(0, TOOLS)
import parameter_sweep


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(TOOLS, script), *args],
                          capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory() as td:
        csv_path = os.path.join(td, "report.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write("SetupID,Direction,Confidence,NetProfit,EntryLots,ProfitCapturePct\n")
            pnl = [10, -5, 8, -3, 12, -4, 6, -2, 9, -1] * 4  # 40 trades
            for i, p in enumerate(pnl, 1):
                f.write(f"{i},BUY,4,{p},0.10,45.0\n")
            f.write("\nSUMMARY,Value\nNetProfit,100.00\n")

        ev_path = os.path.join(td, "events.jsonl")
        with open(ev_path, "w", encoding="utf-8") as f:
            for i, code in enumerate(["GUARD_HIGH_VOL_BLOCK", "READY", "ENTRY", "INFO"]):
                f.write(json.dumps({"ts": f"2026-01-01T00:00:0{i}Z", "symbol": "BTCUSD",
                                    "magic": 2475176, "code": code,
                                    "msg": f"msg {i} with \"quote\" and \\ slash"}) + "\n")

        # top-N CSV: missing / non-finite scores render blank, never crash
        top_csv = os.path.join(td, "sweep_top.csv")
        parameter_sweep.write_top_csv([
            {"combo": {"InpPips": "5"}, "score": None, "trades": 3},
            {"combo": {"InpPips": "10"}, "score": 1.5, "trades": 7},
            {"combo": {"InpPips": "15"}, "score": float("-inf"), "trades": 2},
            {"combo": {"InpPips": "16"}, "score": float("inf"), "trades": 1},
            {"combo": {"InpPips": "17"}, "score": float("nan"), "trades": 1},
        ], top_csv)
        cells = open(top_csv, encoding="utf-8").read().splitlines()
        assert cells == [
            "InpPips,score,trades",
            "5,,3",
            "10,1.5000,7",
            "15,,2",
            "16,,1",
            "17,,1",
        ], cells

        # analyze + dashboard
        out = os.path.join(td, "out")
        r = run("analyze.py", "--csv", csv_path, "--events", ev_path, "--out", out)
        assert r.returncode == 0, r.stderr
        summary = json.load(open(os.path.join(out, "summary.json")))
        stage = next(iter(summary["stages"].values()))
        m = stage["metrics"]
        assert m["trades"] == 40, m
        assert m["sample_gate_pass"] is True, m
        assert m["profit_factor"] > 1, m
        assert m["win_rate_pct"] == 50.0, m
        html = open(os.path.join(out, "dashboard.html"), encoding="utf-8").read()
        assert "<html" in html and "Profit factor" in html
        assert summary["events"]["guard_blocks"] == 1

        # ingest
        norm = os.path.join(td, "norm.json")
        r = run("ingest_mt5.py", csv_path, "-o", norm)
        assert r.returncode == 0, r.stderr
        n = json.load(open(norm))
        assert len(n["trades"]) == 40, len(n["trades"])

        # audit chain
        chain = os.path.join(td, "chain.jsonl")
        r = run("audit.py", "append", "--in", ev_path, "--out", chain)
        assert r.returncode == 0, r.stderr
        r = run("audit.py", "verify", "--in", chain)
        assert r.returncode == 0, r.stderr
        # tamper -> must fail
        lines = open(chain, encoding="utf-8").read().splitlines()
        obj = json.loads(lines[1])
        obj["record"]["msg"] = "TAMPERED"
        lines[1] = json.dumps(obj, sort_keys=True, separators=(",", ":"))
        open(chain, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        r = run("audit.py", "verify", "--in", chain)
        assert r.returncode == 1, "tamper not detected"

        # live monitor degrades cleanly without PyMtApi5
        r = run("live_monitor.py", "--once", "--out", os.path.join(td, "live.jsonl"))
        assert r.returncode in (0, 3), (r.returncode, r.stderr)

    print("rnd self-check: PASS")


if __name__ == "__main__":
    main()
