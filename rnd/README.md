# EzyMap V3.190 BTCUSD — R&D tooling

Offline analysis + observability stack built from the 13-repo research
(see [RND_FINDINGS.md](../docs/RND_FINDINGS.md)). No new Python deps:
everything is Python 3 stdlib.

## Tools

| Tool | Purpose | Source pattern |
|------|---------|----------------|
| `tools/analyze.py` | Parse EA CSV + JSONL event log -> `summary.json` + self-contained `dashboard.html` | freqtrade backtest schema, Nexus/EA31337 dashboard, TradeMemory event contract |
| `tools/ingest_mt5.py` | Normalize MT5 HTML/XML tester reports + EA CSV -> JSON for `analyze.py` | geraked MT5 reports, freqtrade ingestion |
| `tools/audit.py` | SHA-256 forward-chained audit log (`append`/`verify`) | mnemox-ai/tradememory-protocol (MIT pattern) |
| `tools/live_monitor.py` | Optional read-only stream from a local MT5 terminal via `PyMtApi5` | vdemydiuk/mtapi (MIT) |
| `tests/self_check.py` | Assert-based self-check; generates synthetic data; no framework | — |

## Quick start

```bash
# 1. Run the EA in MT5 Strategy Tester (or live) with
#    InpEzyJsonEventLog=true to get a JSONL event file in Common\Files.
#    Export the tester report (HTML) and the EA CSV report too.

# 2. Normalize the MT5 report (optional if using EA CSV directly)
python3 rnd/tools/ingest_mt5.py Report.html -o rnd/out/stage0.json

# 3. Analyze + build dashboard
python3 rnd/tools/analyze.py \
    --csv "EzyMap_..._Report.csv" \
    --events "EzyMap_V3_190_BTCUSD_Events_BTCUSD_*.jsonl" \
    --out rnd/out

# Open rnd/out/dashboard.html in any browser. No server needed.
```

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
