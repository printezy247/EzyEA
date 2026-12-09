# EzyMap V3.190 BTCUSD — R&D tooling

Offline analysis + observability stack built from the 13-repo research
(see [RND_FINDINGS.md](../docs/RND_FINDINGS.md)). No new Python deps:
everything is Python 3 stdlib.

## Tools

| Tool | Purpose |
|------|---------|
| `tools/analyze.py` | Any EA CSV + JSONL event log → `summary.json` + self-contained `dashboard.html` (win rate, expectancy, profit factor, drawdown, sample-size gate, event-code counts) |
| `tools/ingest_mt5.py` | Normalize MT5 HTML/XML tester reports + EA CSV into JSON for `analyze.py` |
| `tools/audit.py` | SHA-256 forward-chained tamper-evident audit log (`append`/`verify`) |
| `tools/live_monitor.py` | Optional read-only PyMtApi5 stream from a local MT5 terminal into the generic event schema |
| `tools/review_gate.py` | Post-build performance review gate: runs analyze.py, prints verdict, asks human to review |
| `tests/self_check.py` | Assert-based self-check; generates synthetic data; no framework |

## Generic EA event schema

Any MT5 EA you refine can emit one JSONL line per event using the contract in
`rnd/schema/EA_EVENT_SCHEMA.md` (`ts, symbol, magic, code, msg`). Stable codes:
`READY`, `ENTRY`, `CLOSE`, `PARTIAL_TP`, `SCALE_IN`, `TRAIL_ARM`, `BE_LOCK`,
`GUARD_*`, `RECONCILE`, `INFO`. Codes starting with `GUARD_` are auto-counted
as guard blocks in the dashboard.
## Quick start — dashboard for any refined EA

Run your EA in MT5 Strategy Tester (or live) and export:
  * the EA CSV report, and
  * the EA JSONL event log (from its `InpEzyJsonEventLog` input, if enabled).

Then build the dashboard:

```bash
# Option A: EA CSV + JSONL events directly
python3 rnd/tools/analyze.py \
    --csv "MyEA_Report.csv" \
    --events "MyEA_Events_*.jsonl" \
    --title "MyEA v2 — BTCUSD" \
    --ea-name "MyEA v2" \
    --out rnd/out

# Option B: MT5 HTML/XML report first (optional)
python3 rnd/tools/ingest_mt5.py Report.html -o rnd/out/stage0.json
python3 rnd/tools/analyze.py \
    --normalized rnd/out/stage0.json \
    --title "MyEA v2 — BTCUSD" \
    --ea-name "MyEA v2" \
    --out rnd/out

# Open rnd/out/dashboard.html in any browser. No server needed.
```

## Post-build review gate

After any EA / `.mq5` build, run the review gate so a human reviews performance:

```bash
python3 rnd/tools/review_gate.py \
    --csv "MyEA_Report.csv" \
    --events "MyEA_Events_*.jsonl" \
    --out rnd/out \
    --ea-name "MyEA v2" \
    --prompt "Review this EA build?"
```

It prints win rate, net profit, profit factor, expectancy, max drawdown,
sample-gate pass/fail, and verdict, then pauses for `y/n`. In CI (non-TTY) it
prints the summary and exits 1 so the artifacts (`dashboard.html`,
`summary.json`) are uploaded for a human review step — it never blocks a build.

CI integration: `.github/workflows/ci.yml` runs `review_gate.py --no-input`
after the compile step and uploads the dashboard/summary as artifacts.

## Audit chain (TradeMemory-style)

```bash
python3 rnd/tools/audit.py append --in rnd/out/events.jsonl --out rnd/out/chain.jsonl
python3 rnd/tools/audit.py verify --in rnd/out/chain.jsonl
```

Any edit to a past record breaks every later link — tamper detected.

## Live monitor (optional, needs MT5 on the same machine)

This container cannot reach your MT5 terminal. On the machine running MT5:

1. Install `PyMtApi5` from https://github.com/vdemydiuk/mtapi and attach the
   MtApi5 expert to a chart (WebSocket port 8228 by default).
2. `PYTHONPATH=/path/to/mtapi python3 rnd/tools/live_monitor.py --out live.jsonl
   --poll-seconds 5` — read-only, places no orders.
3. Feed `live.jsonl` to `analyze.py --events`.

If PyMtApi5 isn't available the tool exits with code 3 and does nothing.

## EA-side logging

Two new inputs (both default OFF, so baseline behaviour is unchanged):

- `InpEzyJsonEventLog` — mirror every `Log()` call to a JSONL file in
  `Common\Files` with UTC timestamp, symbol, magic, stable event code, message.
- `InpEzyJsonEventLogPrefix` — filename prefix.

Event codes are stable even if log text is reworded: `GUARD_HIGH_VOL_BLOCK`,
`GUARD_SESSION_BLOCK`, `S4_CONFIRMED`, `S4_TIMEOUT_FALLBACK`, `SCALE_IN`,
`PARTIAL_TP`, `RISK_CAP_BLOCK`, `READY`, `ENTRY`, `CLOSE`, `RECONCILE`, `INFO`.

## Verification

```bash
python3 rnd/tests/self_check.py     # must print: rnd self-check: PASS
```

The EA is compiled in CI with real MetaEditor (`.github/workflows/ci.yml`).
