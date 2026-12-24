# AGENTS.md — EzyEA Autonomous Agent Operating Manual

**Purpose:** This file lets any AI agent work on this project autonomously — no need to ask the user about trading skills, MCP servers, EA structure, or which repos were researched. Read this file first; it contains all context.

---

## 1. Project identity

- **Repo:** `EzyEA` — MT5 EzyMap EA family + R&D observability tooling.
- **Working branch:** `main` (default). No open PRs unless actively working.
- **Primary EA (refined & CI-verified):** `src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5`
- **CI:** `.github/workflows/ci.yml` compiles every `.mq5` with real MetaEditor (Wine, `psyb0t/mql-compiler`).
- **Git policy (adopted):**
  1. Commit after every review / fix / build unless asked otherwise.
  2. Verify locally with `act` before pushing — `act` is the gate; skip
     remote `gh`/CI/Actions checks entirely (do not poll PR checks).
  3. Squash merge all PRs.
  4. Delete all feature branches back to `main` after merge (local + remote).
  5. Report completion with the refined file list.

---

## 2. Repository layout

```
/src/MQL5/              — MQL5 EA source files (.mq5), compiles to .ex5 next to source
/rnd/                   — R&D observability tooling (Python 3 stdlib only)
  tools/                — CLI tools (see section 4)
  schema/               — Data contracts any EA can emit
  tests/                — self_check.py (stdlib asserts, no framework)
  README.md             — R&D tooling usage docs
/docs/                  — RND_FINDINGS.md (13 researched repos verdicts)
/.github/workflows/ci.yml
```

---

## 3. What already exists (do not re-invent)

| Capability | File | Status |
|---|---|---|
| Real MetaEditor compile + structural brace check | `.github/workflows/ci.yml` | Done |
| JSONL event log in EA (default OFF) | `src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5` | Done (`InpEzyJsonEventLog`, `InpEzyJsonEventLogPrefix`) |
| Offline analyzer + self-contained HTML dashboard | `rnd/tools/analyze.py` | Done (any EA CSV + JSONL → `dashboard.html` + `summary.json`) |
| MT5 HTML/XML report ingestion | `rnd/tools/ingest_mt5.py` | Done |
| SHA-256 forward-chained audit log | `rnd/tools/audit.py` | Done (`append` / `verify`) |
| Post-build review gate | `rnd/tools/review_gate.py` | Done (human y/n review; CI non-blocking) |
| Generic EA event schema | `rnd/schema/EA_EVENT_SCHEMA.md` | Done |
| Synthetic self-check | `rnd/tests/self_check.py` | Done (PASS) |

---

## 4. R&D tool CLI reference (stdlib only, no `pip install` unless noted)

### `python3 rnd/tools/analyze.py`
Build a dashboard for ANY refined EA.
```
--csv      report.csv [...]
--events   events.jsonl [...]
--normalized stage0.json stage1.json [...]
--out      rnd/out
--title    "My EA v2 — BTCUSD"   (page title)
--ea-name  "MyEA v2"             (summary header)
```
Outputs `rnd/out/dashboard.html` (open in browser) + `rnd/out/summary.json`.

### `python3 rnd/tools/ingest_mt5.py`
```
report.html|report.csv|report.xml -o stage0.json
```
MT5 Strategy Tester HTML/XML → normalized JSON for `analyze.py --normalized`.

### `python3 rnd/tools/agent_run.py` — agent one-shot loop
```
--ea src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5
--from 2026.12.09 --to 2026.12.14   (any date range)
--symbol BTCUSD --timeframe H1 --deposit 10000
--out rnd/out/agent                 [--set-file X.set] [--skip-compile]
```
Runs the whole review loop headless: **compile (MetaEditor under Wine) →
Strategy Tester backtest (tester.ini + /config:) → ingest → analyze
(dashboard + summary.json) → review gate**. Run with the sandbox off
(Wine). Requires the MT5 terminal to be closed (single-instance guard,
exit 4). Exit codes: 0 OK, 2 prerequisites missing, 3 timeout, 4 terminal
running, 5 compile failed, 6 no reports, 7 analyze failed. An agent doing
EA work should run this instead of asking the user to open MT5.

### `python3 rnd/tools/daily_test.py` — the V5 grid EA dev standard (daily tests)
```
python3 rnd/tools/daily_test.py 2026-12-07 [2026-12-08 ...]
```
Runs one **single-day** backtest per date on `BTCUSD.sc` (M5, every tick,
USD deposit) and reports the throughput KPIs that drive maker-grid
development: **round-trip TRADES per day** and **LOTS traded per day**,
plus PnL / PF / win-rate / max-DD as the quality check.

- Requires the MT5 built-in MCP on 127.0.0.1:22346 (MT5 must be open). The
  client is `rnd/tools/mt5_mcp.py`: it reads `MT5_MCP_TOKEN`, else
  `~/.config/ezyea/mt5_mcp_token`, and refuses tools that place or change orders.
  Offline check: `python3 rnd/tests/test_mt5_mcp.py`.
- The MCP has no compile tool; compile with section 11.
- The report JSON has no lot field; **lots/day** is read from the EA's own
  per-deal CSV in the tester agent's Common/Files (Wine):
  `~/.mt5/drive_c/users/jack/AppData/Roaming/MetaQuotes/Terminal/Common/Files/`.
- Writes `/tmp/opencode/daily_baseline.json` when any day succeeds.

**V5 grid baseline (last week, 2026-12-07 → 12-11, InpLotPerLevel=0.01):**
per-day **37 trades / 0.37 lots / −$0.09** (weekly 185 trades, 1.84 lots,
−$0.43). Note lots = trades × min-lot until risk-scaled sizing is enabled,
so "lots/day" is currently a mirror of "trades/day".

**Size-up (fewer trades, bigger lots) is structurally lossy (2026-12-18):**
Sweeping the trade-shape window (step 0.4–0.5, L20, lot 0.04–0.1) at <500
trades/day shows a **constant ~$0.20 loss/lot**, every day, independent of
lot size. Triple-barrier with SL = 1 step means a wider step (needed for
fewer dense trades) also widens the stop, so spread + stop distance produce
a fixed per-lot bleed. To hit 20–30 lots/day needs ~2 concurrent lots =
~$950–1000 of full-notional margin (1 lot = 0.01 BTC ≈ $463); on $500 only
~5–10 lots/day are margin-feasible. At 0.5-ATR step the 5-day week was
~473 trades / 23 lots / −$5 / day. The edge is negative and **capital
cannot fix it** — only a loss filter (wider TP / spread skip) can.

**BTCUSD.sc throughput + margin facts (hard-won, 2026-12-18):**
- **Fill-rate ceiling ≈ 800 round-trips / ~8.0 lots per day** — measured on
  the busiest day (Mon 2026-12-07) by sweeping step × levels with gates off.
  It plateaus at `InpGridStepATRMult=0.25, InpLevelsPerSide=30`; denser than
  that adds zero fills (802 is the asymptote).
- **At that ceiling the edge is negative** (PF ≈ 0.51, ~−$0.83/day): tighter
  step → more spread paid per round-trip. Max-lots and positive edge are in
  direct tension; no config maximizes both.
- **Live margin is the real ceiling on small deposits.** Symbol spec:
  `calculation_mode="forex without leverage"` (leverage IGNORED, margin =
  full notional), `contract_size=0.01`, `currency_margin=BTC`,
  `volume_min=0.01`, `volume_max=100`. So **1 min-lot (0.01) = 0.0001 BTC ≈
  $4.55 notional**, and a $5 (500 USC) account can hold ~**1 concurrent
  position**. The tester's "leverage 100" OVERSTATES live throughput; verify
  live margin before funding.

**Margin-aware sizing added (2026-12-18, cent-native).** `RefreshSizing()`
sizes every grid level from `OrderCalcMargin()` in *account currency*, so it
is correct on a cent account (USC) now and a standard account (USD) later
with zero code change — this is the "read the account, not the dollar value"
behavior. Inputs: `InpUseMarginSizing`, `InpGridMarginUtilPct` (default 95),
`InpMaxLotPerLevel`. `InpLotPerLevel=0` spreads free margin evenly across the
2×N lattice; a named lot is used as-is but the placement still stops at the
affordable cap (`CanReserveMore`), so over-margin degrades to fewer levels,
never "not enough money" spam.

**CRITICAL tester-vs-live margin gap (measured 2026-12-18).** The tester
honors `leverage 100`, so on a $5 run `OrderCalcMargin()` returned
`1lotMargin=$0.95/lot` (anchor ~47,600); the live symbol is
`forex without leverage` → **~$460/lot**. The EA therefore sized 0.05/lot
×50 levels = 5-lot budget in the tester (trades≈618/day, ≈15.8 lots,
≈−$2.94/day, DD≈60%), but live will read the true margin and degrade to ~1
min-lot. **The EA code is correct; the tester cannot simulate this symbol's
margin faithfully.** Never quote tester lots/day as live lots/day for
BTCUSD.sc until a funded/demo cent account confirms the real `1lotMargin`.

### `python3 rnd/tools/review_gate.py`
```
--csv ... --events ... --out rnd/out --ea-name "MyEA" --prompt "Review this build?"
```
Prints metrics, pauses for `y/n`. CI: add `--no-input` (prints summary, exits 1, never blocks). Never blocks a build — use `continue-on-error: true` + artifact upload.

### `python3 rnd/tools/audit.py`
```
append --in events.jsonl --out chain.jsonl
verify --in chain.jsonl
```
Tamper-evident SHA-256 forward chain.

### `python3 rnd/tests/self_check.py`
```
python3 rnd/tests/self_check.py   # must print: rnd self-check: PASS
```

---

## 5. Data contracts (any MT5 EA can emit these)

### Event schema (`rnd/schema/EA_EVENT_SCHEMA.md`) — one JSONL line per event
```json
{"ts":"2026-01-15T08:30:00Z","symbol":"BTCUSD","magic":2475176,"code":"ENTRY","msg":"ticket=12345 buy 0.10 @ 67120.50"}
```
Stable codes: `READY`, `ENTRY`, `CLOSE`, `PARTIAL_TP`, `SCALE_IN`, `TRAIL_ARM`, `BE_LOCK`, `GUARD_*`, `RECONCILE`, `INFO`. Codes starting with `GUARD_` auto-counted as guard blocks.

### Trade schema (output of `ingest_mt5.py` / input to `analyze.py`)
```json
{"id":"123","direction":"BUY","pnl":45.50,"lots":0.10,"capture":45.0,"summary":{}}
```

---

## 6. How to add a new EA refinement (agent checklist)

1. Create `src/MQL5/<EA_NAME>.mq5` (or copy/refine an existing one).
2. Add event-logging inputs: `InpEzyJsonEventLog=true`, `InpEzyJsonEventLogPrefix="<EA_NAME>"`.
3. Emit events per `rnd/schema/EA_EVENT_SCHEMA.md` on every `Log()` / trade lifecycle.
4. Run in MT5 Strategy Tester → export CSV report + HTML report + JSONL event log.
5. `python3 rnd/tools/ingest_mt5.py Report.html -o rnd/out/stage0.json`
6. `python3 rnd/tools/analyze.py --csv report.csv --events events.jsonl --out rnd/out --title "<EA> — <Symbol>" --ea-name "<EA>"`
7. Open `rnd/out/dashboard.html`; review metrics (win rate, PF, expectancy, max DD, sample gate).
8. `python3 rnd/tools/review_gate.py --csv ... --events ... --out rnd/out --ea-name "<EA>"` → confirm `y`.
9. `python3 rnd/tests/self_check.py` → PASS.
10. Commit on a feature branch, squash-merge to `main`, delete branch.

---

## 7. Researched repos — adopted patterns (do not copy proprietary code)

From `docs/RND_FINDINGS.md` (13 repos reviewed):

| # | Repo | Pattern adopted | How it's used here |
|---|---|---|---|
| 1 | mnemox-ai/tradememory-protocol | SHA-256 chained audit trail, outcome-weighted recall | `rnd/tools/audit.py` (MIT pattern, no broker keys) |
| 2 | EA31337/EA31337 | MT4/MT5 framework, SET files, Wine+MetaEditor compile | CI compile toolchain + SET-file convention |
| 3 | geraked/metatrader5 | Backtest-report format/columns | `rnd/tools/ingest_mt5.py` HTML/XML parsing |
| 4 | vdemydiuk/mtapi | MT5 terminal bridge over WebSocket | (removed 2026-12-14; pattern only) |
| 5 | EarnForex/PositionSizer | Risk-based lot calc, margin-aware sizing | Reference for position sizing logic |
| 6 | elrizwiraswara/nyao_scalper_mt5 | Signal scoring, dead-market filter, restart-safe state, on-chart dashboard | MQL5 include library patterns |
| 7 | Opselon/NexusTradingForexBot | FastAPI+SSE dashboard, immutable SQLite ledger, forensic bug ledger | **ADOPT PATTERNS ONLY** (proprietary — do not copy code) |
| 9 | freqtrade/freqtrade | Backtest schema, hyperopt sweeps, plot-profit, edge analysis | `rnd/tools/analyze.py`, `parameter_sweep.py` |
| 13 | Rikj000/MoniGoMani | Weighted signal + hyperopt | Concept for future optimization |

**Non-goals (explicitly skipped):** ccxt/binance crypto code, Superalgos runtime, MCP server wholesale, Nexus proprietary code.

---

## 8. CI gate (`act` required before push)

- `.github/workflows/ci.yml` runs: structural brace check → real MetaEditor compile → best-effort headless backtest (`backtest_runner.py`, degrades if no MT5 terminal) → review gate (`--no-input`, non-blocking; reads `rnd/out/backtest/*_Report.csv` from the backtest job's uploaded artifact) → artifact upload.
- Before pushing: `act -W .github/workflows/ci.yml` must pass locally.
- Never push directly to `main` without a PR; squash-merge; delete feature branch.

---

## 9. What remains (open work)

The roadmap items previously listed here are implemented: the webhook
receiver (stdlib + FastAPI variants), headless backtest runner, trade
schema, MQL5 include library, parameter sweep, evidence ledger. Open items,
in rough priority order:

1. `rnd/tools/parameter_sweep.py --run-backtests` end-to-end on a real
   MT5/Wine machine (the CLI path is implemented; no terminal has been
   available to validate it here — `backtest_runner.py` exits 2
   cleanly without Wine/terminal, so the failure mode is safe).
2. A sweep integration test against `rnd/tests/self_check.py` covering
   `.set` rendering and grid expansion (currently manual verification).
3. Remaining `rnd/schema/EA_TRADE_SCHEMA.md` fields emitted from the EA
   (price levels and MFE/MAE are consumed by the analyzer; emission is
   still file-side instrumentation).
4. `.github/workflows/ci.yml` review step assumes the backtest artifact
   exists; it skips cleanly otherwise, but wiring the review gate to a
   cached reference run would make it meaningful on PRs.

## 10. Phase-1 drawdown gates (wired 2026-12-13)

Three optional gates in `src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5`. All
default OFF, so an unmodified `.set` behaves exactly as before.

| Input | Default | Effect |
|---|---|---|
| `InpUseCostGate` | false | Block an entry whose round-trip cost (spread + `InpCostGateSlippagePoints`) exceeds `InpCostGateMaxPctOfStop` of its stop distance |
| `InpUseSpreadRegimeGate` | false | Block entries when spread exceeds calibrated median x `InpSpreadRegimeGateMultiplier`. Needs `InpAutoCalibrateSpreadCap=true` |
| `InpUseConsecutiveLossCooldown` | false | After `InpMaxConsecutiveLosses` losing closes in a row, pause entries for `InpLossCooldownMinutes` |

Enforced on all three entry paths (`PlacePersistentLayer`, `PlaceOneLayer`,
`SubmitDirectZeroConfMarket`) via `EntryDrawdownGatesAllow()`, after the
spread filter and before submission.

**Two invariants to preserve when editing:**

1. Every gate fails OPEN on missing data — no readable tick, zero stop
   distance, or median not yet calibrated. A data gap must never lock
   trading out.
2. The loss streak is rebuilt from deal history in `OnInit()` by
   `RebuildConsecutiveLossStreak()`. Removing that rebuild means a terminal
   restart forgives a losing run and reopens entries the cooldown exists to
   block.

Blocks log `GUARD COST GATE`, `GUARD SPREAD REGIME` or `GUARD LOSS COOLDOWN`.
`EzyEventCode()` maps these to `GUARD_COST_GATE`, `GUARD_SPREAD_REGIME` and
`GUARD_LOSS_COOLDOWN`, so the R&D analyzer counts them as guard blocks.

Cost-gate arithmetic check (BTCUSD, digits=2, 120-price stop, 2527-point
spread, 100-point slippage): cost is 21.67% of the stop against a 25% limit,
which matches the figure in the input comment block.

## 12. Verified: V5 daily guard fix (2026-12-20)

Root cause: `DailyGuardAllows()` latched `g_dayBreached=true` and flattened,
but `OnTradeTransaction`'s refill block re-opened every closed position on
the next tick — so after a breach, fills kept printing all day and DD kept
growing (12-18 reached 39.8% despite a 10% cap).

Fix (two lines in `src/MQL5/EzyMap_V5_100_BTCUSD_SC_GRID.mq5`):
1. `DailyGuardAllows()`: set `g_gridBuilt = false` after flattening, so the
   refill path cannot re-open what it just closed.
2. `OnTradeTransaction` refill block: gate on `!g_dayBreached` so refills
   never run on a breached day.

Verification (BTCUSD.sc M5 every tick, $5 start = 500 USC, all 5 days 12-14→12-18):
- Before fix: trades/day 62-213, net -0.60 to -1.99, DD 12-39.8%; 155 fills
  continued after the 12-18 04:16 guard trip.
- After fix: every day hard-caps at exactly -$0.50 (10% of day-start equity),
  zero fills/closes after the breach. Guard enforced on all 5 days.
- Compile: MetaEditor via Wine, `0 errors, 0 warnings`.
- Edge (PF) remains negative (0.0-0.49 across step/sl/trend-pause/cost-gate
  sweeps); only wider TP/spread-skip can fix it — the EA only supports
  equal-step TP/SL today.

## 11. Local compile without CI

**Compile order: local MT5 MetaEditor first, docker fallback.**

### Method 1 (preferred) — local MT5 app via Wine

If the MT5 app is installed at `~/.mt5` (portable Wine prefix), compile with
its own MetaEditor — no docker needed, and it uses the same terminal that
runs the EA:

```bash
mkdir -p "$TMPDIR/cisrc-local/MQL5"
cp src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 "$TMPDIR/cisrc-local/MQL5/"
chmod -R 777 "$TMPDIR/cisrc-local"
WINEPREFIX="$HOME/.mt5" timeout 150 wine \
  "C:\Program Files\MetaTrader 5\MetaEditor64.exe" \
  /compile:"Z:\\tmp\\claude-1000\\cisrc-local\\MQL5\\EzyMap_V3_190_REFINED_BTCUSD.mq5" \
  /log
```

Notes:
- Run with the sandbox off — Wine needs the real filesystem and display.
- `Z:` maps the Linux root; adjust the staged path after `Z:` if `$TMPDIR`
  differs (`echo $TMPDIR`).
- Success check: the `.log` next to the source ends with
  `Result: 0 errors, 0 warnings`. The `.ex5` appears next to the `.mq5`.
- Verified 2026-12-14: 0 errors, 0 warnings, ~25 s.

### Method 2 (fallback) — docker image CI uses

Only if `~/.mt5/drive_c/Program Files/MetaTrader 5/MetaEditor64.exe` is
missing (and `docker` daemon is reachable — needs the sandbox off):

```bash
mkdir -p /tmp/cisrc/MQL5
cp src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 /tmp/cisrc/MQL5/
chmod -R 777 /tmp/cisrc
docker run --rm --security-opt seccomp=unconfined --ipc=host \
  --shm-size=512m -e XDG_RUNTIME_DIR=/tmp -v /tmp/cisrc:/src \
  psyb0t/mql-compiler:latest --text --werror \
  /src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5
```

Success prints `OK   MQL5/....mq5 -> MQL5/....ex5 (0 warnings)`. The image
caches the Wine prefix and MetaEditor install on first run (about 90 s),
then compiles in seconds. `.compile_stage/` is gitignored local scratch.

When you implement any of these, update this AGENTS.md and `rnd/README.md`,
then commit per git policy.
