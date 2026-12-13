# EzyEA — MT5 EA System & R&D Observability

Complete EA refinement system for the EzyMap MT5 EA family. Any AI agent can
refine, backtest, analyze, and monitor **any EA** in this repo without needing
to ask about trading skills, MCP, or EA structure — see `AGENTS.md` for the
autonomous-agent operating manual.

Built from 13 researched repos (see `docs/RND_FINDINGS.md`). No new Python
deps: everything is Python 3 stdlib.

---

## Repository layout

```
/src/MQL5/                          — MQL5 EA sources (.mq5), real MetaEditor compile in CI
/src/MQL5/Include/EzyMap/           — MQL5 include library any EA can #include
  EzyMap_EventLib.mq5               — JSONL event logging (EA_EVENT_SCHEMA)
  EzyMap_RiskLib.mq5                — margin-aware position sizing
  EzyMap_DashboardLib.mq5           — on-chart dashboard
/rnd/                               — R&D observability tooling
  tools/                            — CLI tools
  server/                           — webhook/REST receiver
  schema/                           — data contracts any EA can emit
  tests/                            — self_check.py
AGENTS.md                           — autonomous agent manual
.github/workflows/ci.yml            — MetaEditor compile + review gate + artifacts
```

---

## Data contracts (any MT5 EA can emit these)

### Event schema — `rnd/schema/EA_EVENT_SCHEMA.md`
One JSONL line per lifecycle event: `ts, symbol, magic, code, msg`.
Stable codes: `READY`, `ENTRY`, `CLOSE`, `PARTIAL_TP`, `SCALE_IN`,
`TRAIL_ARM`, `BE_LOCK`, `GUARD_*`, `RECONCILE`, `INFO`.

### Trade schema — `rnd/schema/EA_TRADE_SCHEMA.md`
One JSON line per closed trade: id, ticket, symbol, magic, direction,
open/close time & price, lots, pnl, net_pnl, sl/tp, MFE/MAE, setup_id,
stage, tags, broker/account/server.

---

## R&D tool CLI reference

| Tool | Purpose |
|------|---------|
| `tools/analyze.py` | Any EA CSV + JSONL events → `summary.json` + self-contained `dashboard.html` |
| `tools/ingest_mt5.py` | MT5 HTML/XML tester report + EA CSV → normalized JSON |
| `tools/review_gate.py` | Post-build performance review gate (human y/n; CI non-blocking) |
| `tools/audit.py` | SHA-256 forward-chained tamper-evident JSONL log |
| `tools/evidence_ledger.py` | SQLite immutable forensic ledger (`init`/`append`/`verify`/`query`) |
| `tools/live_monitor.py` | Optional read-only PyMtApi5 stream from local MT5 terminal |
| `tools/backtest_runner.py` | Headless MT5 Strategy Tester automation under Wine |
| `tools/parameter_sweep.py` | Freqtrade-style hyperopt over EA input grids |
| `server/webhook_receiver.py` | Zero-dep HTTP webhook for MT5 EAs via WebRequest() |
| `server/webhook_receiver_fastapi.py` | FastAPI/OpenAPI variant (`pip install fastapi uvicorn`) |
| `tests/self_check.py` | Synthetic-data self-check → PASS |

---

## Quick start — dashboard for any refined EA

Run your EA in MT5 Strategy Tester (or live) and export:
  * the EA CSV report, and
  * the EA JSONL event log (from its `InpEzyJsonEventLog` input).

```bash
# Build the dashboard (any EA, any symbol)
python3 rnd/tools/analyze.py \
    --csv "MyEA_Report.csv" \
    --events "MyEA_Events_*.jsonl" \
    --title "MyEA v2 — BTCUSD" \
    --ea-name "MyEA v2" \
    --out rnd/out

# Open rnd/out/dashboard.html in any browser. No server needed.
```

Optionally normalize an MT5 HTML/XML tester report first:

```bash
python3 rnd/tools/ingest_mt5.py Report.html -o rnd/out/stage0.json
python3 rnd/tools/analyze.py \
    --normalized rnd/out/stage0.json \
    --title "MyEA v2 — BTCUSD" --ea-name "MyEA v2" \
    --out rnd/out
```

---

## Post-build review gate

After any EA / `.mq5` build, run the review gate so a human reviews
performance before approving:

```bash
python3 rnd/tools/review_gate.py \
    --csv "MyEA_Report.csv" \
    --events "MyEA_Events_*.jsonl" \
    --out rnd/out \
    --ea-name "MyEA v2" \
    --prompt "Review this EA build?"
```

Prints win rate, net profit, profit factor, expectancy, max drawdown,
sample-gate pass/fail, verdict, then pauses for `y/n`. CI runs it with
`--no-input` (prints summary, exits 1, never blocks a build) and uploads
`dashboard.html` + `summary.json` as artifacts.

---

## Live monitoring & webhooks (optional)

### Local MT5 API stream (read-only)
```bash
python3 rnd/tools/live_monitor.py \
    --host 127.0.0.1 --port 8228 \
    --symbol BTCUSD --magic 2475176 \
    --out live_events.jsonl --poll-seconds 5
```
Requires the MtApi5 expert (`MtApi5.ex5`) on a chart in the local MT5 terminal
(default WebSocket port 8228) plus `pip install websockets`. The Python client
`PyMtApi5` is vendored at `rnd/vendor/PyMtApi5` (MIT, from vdemydiuk/mtapi) —
no PYTHONPATH setup needed. Terminal-side install: copy `MtApi5.ex5` into the
terminal's `MQL5/Experts/` and `MT5Connector.dll` (shipped as
`MT5Connector5.dll` in the mtapi v2.1.0 MSI) into the Windows system DLL path.
Exits code 3 cleanly when the expert is not attached. Feed `live_events.jsonl`
to `analyze.py --events`.

### Webhook / REST server (MT5 EAs POST via WebRequest())
```bash
python3 rnd/server/webhook_receiver.py \
    --host 0.0.0.0 --port 8080 \
    --out rnd/out/webhook_events.jsonl \
    --chain rnd/out/webhook_chain.jsonl
```
Zero deps (stdlib `http.server`). Endpoints: `POST /event`, `GET /health`,
`GET /summary`. Each event is validated against the event schema and
SHA-256 chained into the audit log.

MQL5 example:
```mql5
string payload = "{\"ts\":\"2026-01-15T08:30:00Z\",\"symbol\":\"BTCUSD\","
                 "\"magic\":2475176,\"code\":\"ENTRY\",\"msg\":\"ticket=123 buy\"}";
WebRequest("POST", "http://your-server:8080/event",
           "Content-Type: application/json\r\n", payload);
```

### Live data flow — end-to-end test
Verify the full pipeline (MT5 EA → webhook → JSONL → analyzer → dashboard)
with synthetic events:

```bash
python3 rnd/tools/simulate_mt5_events.py --out rnd/out/sim
# Open rnd/out/sim/dashboard/dashboard.html in a browser.
```

This starts the receiver, POSTs synthetic `READY`/`ENTRY`/`GUARD_*`/`PARTIAL_TP`/
`CLOSE`/`RECONCILE` events, verifies the JSONL log, the SHA-256 audit chain
(incl. tamper detection), and builds a dashboard from the events.

### Run the receiver as a shell script
```bash
./rnd/tools/run_webhook_receiver.sh --port 8080 \
    --out rnd/out/webhook_events.jsonl \
    --chain rnd/out/webhook_chain.jsonl
```
Then point your EA's `InpEzyWebhookURL` at `http://127.0.0.1:8080/event` and
set `InpEzyWebhookEnabled=true`.

---

## Backtest automation (headless)

Run an EA in MT5 Strategy Tester under Wine from CI:

```bash
python3 rnd/tools/backtest_runner.py \
    --ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 \
    --terminal /opt/mt5/terminal.exe \
    --mt5-dir /opt/mt5 \
    --symbol BTCUSD --timeframe H1 \
    --from 2025.01.01 --to 2025.06.01 \
    --out rnd/out/backtest
```
The EA must call its `WriteEzyMapBacktestReport()` so the CSV lands in
`Common\Files`. Degrades cleanly (exit 2) if Wine/terminal missing.

---

## Parameter sweep (freqtrade-style grid search)

Two modes. Offline (default): evaluate report CSVs that already exist on disk,
one per combination in grid order, and rank them:

```bash
python3 rnd/tools/parameter_sweep.py \
    --param InpTrailArmPips:5,7,10 \
    --param InpTrailInitialDistancePips:7,10,15 \
    --csv-glob "rnd/out/sweep/*_Report.csv" \
    --events-glob "rnd/out/sweep/*_Events_*.jsonl" \
    --objective profit_factor \
    --min-trades 30 \
    --out rnd/out/sweep_summary.json
```

Auto-run: render one `.set` per combination from a base `.set`, then drive
Strategy Tester through `backtest_runner.py` under Wine, one run per
combination (requires `--ea` and `--mt5-dir`; `--terminal` optional):

```bash
python3 rnd/tools/parameter_sweep.py \
    --base-set EzyMap_V3_190_STAGE0_BASELINE.set \
    --param InpTrailArmPips:5,7,10 \
    --param InpTrailInitialDistancePips:7,10,15 \
    --ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 \
    --mt5-dir /path/to/MT5 \
    --backtest-from 2025.01.01 --backtest-to 2025.06.01 \
    --objective profit_factor --min-trades 30 --run-backtests
```

`--objective` accepts `profit_factor|expectancy|win_rate|net_profit|sample_gate`;
`--min-trades` filters combinations below the threshold before ranking.
Emits `<summary>.json`, `<summary>_top.csv` (top-N for review) and
`<summary>_best.txt` (one `Key=Value` line per input of the best
combination, which doubles as an `.set` overlay).

---

## Forensic evidence ledger (immutable)

```bash
python3 rnd/tools/evidence_ledger.py init --db rnd/out/evidence.db
python3 rnd/tools/evidence_ledger.py append --db rnd/out/evidence.db \
    --kind trade --ref T-12345 \
    --payload '{"symbol":"BTCUSD","pnl":124.80,"magic":2475176}'
python3 rnd/tools/evidence_ledger.py verify --db rnd/out/evidence.db
```
SQLite-backed SHA-256 forward chain (Nexus immutable-ledger pattern).
Any edit to a past row breaks verification.

---

## MQL5 include library (any EA can #include)

```mql5
#include <EzyMap/EventLib.mq5>
#include <EzyMap/RiskLib.mq5>
#include <EzyMap/DashboardLib.mq5>
#include <EzyMap/WebhookLib.mq5>

// In your EA inputs:
input bool   InpEzyJsonEventLog   = false;
input string InpEzyEventLogPrefix = "EA_Events";
input bool   InpEzyWebhookEnabled = false;
input string InpEzyWebhookURL     = "http://127.0.0.1:8080/event";

// In OnInit / OnTradeTransaction / OnDeinit:
EzyEventLogger logger;
logger.Init(MagicNumber, InpEzyEventLogPrefix, InpEzyJsonEventLog);
logger.Write("ENTRY", "ticket=123 buy 0.10 @ 67120");

EzyWebhookHook hook;
hook.Init(InpEzyWebhookURL, MagicNumber, InpEzyWebhookEnabled);
hook.Post("ENTRY", "ticket=123 buy 0.10 @ 67120");  // posts to webhook + local JSONL

EzyRiskCalculator risk;
double lots = risk.CalcLotsForRiskPct(equity, 1.0, entry, stop);
lots = risk.CapLotsByMargin(equity, 25.0, entry, lots);
```

---

## Audit chain (TradeMemory-style)

```bash
python3 rnd/tools/audit.py append --in events.jsonl --out chain.jsonl
python3 rnd/tools/audit.py verify --in chain.jsonl
```
Any edit to a past record breaks every later link — tamper detected.

---

## Verification

```bash
python3 rnd/tests/self_check.py   # must print: rnd self-check: PASS
```

The EA is compiled in CI with real MetaEditor (`.github/workflows/ci.yml`),
followed by the review gate and artifact upload.

---

## Researched repos — adopted patterns

See `docs/RND_FINDINGS.md` for the full 13-repo verdict. Adopted patterns:
tradememory-protocol (SHA-256 audit trail), EA31337 (Wine+MetaEditor compile),
geraked/metatrader5 (report format), vdemydiuk/mtapi (live monitor),
EarnForex/PositionSizer (margin-aware sizing), nyao_scalper_mt5 (signal scoring,
on-chart dashboard), Opselon/NexusTradingForexBot (immutable ledger,
forensic observability — pattern only, no proprietary code),
freqtrade (backtest schema, hyperopt sweep).
