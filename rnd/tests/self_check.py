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

        # MT5 writes HTML reports as UTF-16LE; only Deals "out" rows are
        # closed trades (entries and the balance row must not be counted).
        html_path = os.path.join(td, "report.html")
        report = """<html><body><table><tr><td>Settings</td></tr></table>
        <table>
        <tr><td>Orders</td></tr>
        <tr><th>Open Time</th><th>Order</th><th>Type</th><th>Volume</th></tr>
        <tr><td>2026.12.11 00:05</td><td>2</td><td>buy</td><td>1 / 1</td></tr>
        <tr><td>Deals</td></tr>
        <tr><th>Time</th><th>Deal</th><th>Symbol</th><th>Type</th><th>Direction</th>
            <th>Volume</th><th>Price</th><th>Order</th><th>Commission</th><th>Swap</th>
            <th>Profit</th><th>Balance</th></tr>
        <tr><td>2026.12.11 00:05</td><td>1</td><td>BTCUSD</td><td>balance</td><td></td>
            <td></td><td></td><td></td><td></td><td></td><td>10 000.00</td><td>10 000.00</td></tr>
        <tr><td>2026.12.11 00:05</td><td>2</td><td>BTCUSD</td><td>buy</td><td>in</td>
            <td>1.00</td><td>0.00</td><td>2</td><td>0.00</td><td>0.00</td><td>0.00</td><td>10 000.00</td></tr>
        <tr><td>2026.12.11 01:05</td><td>5</td><td>BTCUSD</td><td>sell</td><td>out</td>
            <td>1.00</td><td>0.00</td><td>2</td><td>0.00</td><td>0.00</td><td>-20.27</td><td>9 979.73</td></tr>
        <tr><td>2026.12.11 02:05</td><td>6</td><td>BTCUSD</td><td>sell</td><td>out</td>
            <td>2.00</td><td>0.00</td><td>3</td><td>0.00</td><td>0.00</td><td>45.50</td><td>10 025.23</td></tr>
        </table></body></html>"""
        open(html_path, "wb").write(report.encode("utf-16"))
        html_norm = os.path.join(td, "norm_html.json")
        r = run("ingest_mt5.py", html_path, "-o", html_norm)
        assert r.returncode == 0, r.stderr
        h = json.load(open(html_norm))
        assert len(h["trades"]) == 2, h["trades"]
        assert [t["pnl"] for t in h["trades"]] == [-20.27, 45.5], h["trades"]
        assert h["trades"][0]["direction"] == "SELL", h["trades"][0]

        # an empty backtest must still render a dashboard, not crash
        empty_csv = os.path.join(td, "empty.csv")
        open(empty_csv, "w", encoding="utf-8").write(
            "SetupID,Direction,Confidence,NetProfit,EntryLots,ProfitCapturePct\n")
        empty_out = os.path.join(td, "empty_out")
        r = run("analyze.py", "--csv", empty_csv, "--out", empty_out)
        assert r.returncode == 0, r.stderr
        assert "Traceback" not in r.stderr, r.stderr
        assert "<html" in open(os.path.join(empty_out, "dashboard.html"),
                               encoding="utf-8").read()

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

        # review gate must not crash (it exits 1 by design in --no-input mode)
        r = run("review_gate.py", "--csv", csv_path, "--out", out,
                "--ea-name", "SelfCheck", "--no-input")
        assert r.returncode == 1, (r.returncode, r.stderr)
        assert "Traceback" not in r.stderr, r.stderr
        assert "Dashboard:" in r.stdout, r.stdout

    print("rnd self-check: PASS")


if __name__ == "__main__":
    main()
