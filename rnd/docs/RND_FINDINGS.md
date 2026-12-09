# EzyMap V3.190 BTCUSD — R&D findings & tooling plan

Source: user request "can we use these to refine …" with 13 repos. This doc is the
decision record for what we adopt, what we skip, and why.

## 1. Per-repo verdict

| # | Repo | License | What it actually is | Verdict for this EA |
|---|------|---------|---------------------|---------------------|
| 1 | mnemox-ai/tradememory-protocol | MIT (proxy extra AGPL) | Decision audit trail + persistent memory for AI trading agents (MCP/REST), SHA-256 chained TDRs, outcome-weighted recall, MT5 sync scripts, 20 tools | **ADOPT pattern** — adopt the *audit-trail + outcome-weighted recall* idea as the EA's own structured event log + offline analyzer. Do not adopt the MCP server wholesale; we only need the data contract. |
| 2 | EA31337/EA31337 | GPL-3.0 | MT4/MT5 multi-strategy EA framework, SET files, compile via Wine+MetaEditor | **Already used** — toolchain (psyb0t/mql-compiler) + stage-set convention. Reference for input naming and SET-file layout. |
| 3 | geraked/metatrader5 | MIT | 12 strategy EAs with backtesting reports | **Reference only** — confirms our backtest-report format and report columns. |
| 4 | vdemydiuk/mtapi | MIT | MT4/MT5 terminal bridge (.NET + Python PyMtApi5) over WebSocket/SBE | **ADOPT as optional live monitor** — Python client can stream deals/positions from a running MT5 terminal into our analyzer without touching the EA. |
| 5 | EarnForex/PositionSizer | Apache-2.0 | Position-sizing EA with risk-based lot calc, margin, swaps | **ADOPT pattern** — cross-check our risk sizing (`RiskPctForSetup`, `CapSetupVolumeForCentSafety`) against an independent reference; borrow margin-aware lot math. |
| 6 | elrizwiraswara/nyao_scalper_mt5 | BSD-3 | M1/M5 scalper with signal scoring, ATR stops, news filter, equity protection, restart-safe state, JSON-ish logging | **ADOPT patterns** — signal-score smoothing, dead-market filter, news filter, restart-safe state, on-chart dashboard. Good model for "better logging". |
| 7 | Opselon/NexusTradingForexBot | Proprietary (MIT README but "All Rights Reserved") | Enterprise XAUUSD scalp engine (PyTorch, SMC, FastAPI canvas dashboard, forensic observability) | **ADOPT patterns only** — FastAPI+SSE dashboard, immutable SQLite ledger, forensic bug ledger, evidence-graded claims. Do not copy code (proprietary). |
| 8 | nkanven/MT4-MT5-Trading-EA-Collections | (no license stated) | Misc EA collection | **Skip** — no license, low signal. |
| 9 | freqtrade/freqtrade | GPL-3.0 | Crypto bot: backtesting, hyperopt, plotting, SQLite trade DB, WebUI | **ADOPT patterns** — backtest result schema, hyperopt-style parameter sweeps, plot-profit, edge analysis. |
| 10 | Superalgos/Superalgos | Apache-2.0 | Visual crypto trading platform, data-mining, backtesting, paper trading | **Skip for code, borrow concepts** — too heavy; its "evidence-graded claims" discipline is worth copying into docs. |
| 11 | ccxt/binance-trade-bot | GPL-3.0 | Crypto arbitrage bot | **Skip** — different asset class (crypto spot), not applicable to MT5 EA. |
| 12 | freqtrade/freqtrade-strategies | GPL-3.0 | Strategy examples | **Skip** — crypto-specific. |
| 13 | Rikj000/MoniGoMani | GPL-3.0 | Freqtrade framework with weighted signals + hyperopt | **Skip code** (archived 2023, GPL), borrow "weighted signal + hyperopt" concept for future optimization. |

## 2. What we will build (R&D stack, in order)

1. **Structured event log in the EA** (`InpEzyJsonLog` + `InpEzyJsonLogPath`).
   - Every `Log()` call also writes one JSONL line to Common\Files with a UTC
     timestamp, setup id, deal ticket, direction, price, and a stable event code.
   - Event codes: `READY_CAPTURED`, `DEPLOY`, `ENTRY`, `PARTIAL_TP`, `TRAIL_ARM`,
     `BE_LOCK`, `CLOSE`, `GUARD_BLOCK`, `DAY_LOCK`, `RECONCILE`, etc.
   - This is the single biggest enabler: any AI agent can read the log and
     reason about the EA without touching MT5.

2. **Offline analyzer + dashboard** (`rnd/tools/analyze.py`).
   - Inputs: the EA's CSV report + JSONL event log + optional MT5 HTML report.
   - Outputs: a self-contained HTML dashboard (no server) + a JSON summary with
     win rate, expectancy, profit factor, drawdown, per-stage comparison,
     per-setup lifecycle, guard-block counts, reconciliation delta.
   - This is the "dashboard to monitor performance" without needing MT5 running.

3. **Backtest ingest pipeline** (`rnd/tools/ingest_mt5.py`).
   - Parses MT5 Strategy Tester HTML/XML reports and the EA CSV into a common
     schema; compares STAGE0..5 side by side with the sample-size gate (>=30
     trades) and the pessimistic-friction (2x slippage) check.

4. **Optional live monitor** (`rnd/tools/live_monitor.py`) using `PyMtApi5`
   (from vdemydiuk/mtapi) to stream deals/positions from a running MT5 terminal
   into the same analyzer. Only useful if the user runs MT5 locally; falls back
   to file-based ingest otherwise.

5. **TradeMemory-style audit chain** (`rnd/tools/audit.py`).
   - SHA-256 forward-chained JSONL of every decision, so an AI agent can detect
     tampering and reproduce a run. MIT, self-contained, no broker keys.

## 3. Explicit non-goals (for now)

- No strategy-logic changes in this PR. The EA must keep compiling byte-for-byte
  baseline behaviour; we add *observability*, not alpha. Strategy refinement
  (weighted signals, news filter, signal smoothing) is a follow-up once we have
  real reports.
- No crypto-exchange code (ccxt/binance-trade-bot/freqtrade) — different asset
  class.
- No Superalgos/Nexus runtime — too heavy; borrow their discipline only.

## 4. Definition of done for this PR

- EA compiles clean with the new logging inputs (default OFF, so behaviour
  unchanged).
- `rnd/tools/analyze.py` runs on a synthetic report and emits a valid HTML
  dashboard + JSON summary.
- `rnd/tools/ingest_mt5.py` parses at least one sample MT5 report format.
- `rnd/tools/audit.py` produces and verifies a chain.
- CI green (verify + compile).
- All committed, pushed, PR merged, branches cleaned.
