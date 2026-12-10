<div align="center">
  <img src="docs/diagrams/hero.svg" alt="EzyEA Hero - Gold & Bitcoin Trading EA" width="240"/>
  <h1>EzyEA</h1>
  <p><strong>MetaTrader 5 Expert Advisor family for XAUUSD & BTCUSD — with full R&D observability tooling.</strong></p>
  <p>CI-compiled EA builds · 26 stage <code>.set</code> files · JSONL event log · offline dashboard · tamper-evident audit chain · headless backtests · parameter sweeps.</p>
</div>

<img src="docs/diagrams/wave-separator.svg" alt="Wave separator" width="100%"/>

<div align="center">

[![MetaTrader 5](https://img.shields.io/badge/MetaTrader%205-EA-0067A5?style=for-the-badge&logo=metatrader&logoColor=white)](https://www.metatrader5.com)
[![MQ5](https://img.shields.io/badge/Language-MQ5-FF8C00?style=for-the-badge)](https://www.mql5.com)
[![Symbols](https://img.shields.io/badge/Symbols-XAUUSD%20%7C%20BTCUSD-FFD700?style=for-the-badge&logo=bitcoin&logoColor=black)](https://www.tradingview.com/symbols/XAUUSD/)
[![CI](https://img.shields.io/badge/CI-MetaEditor%20Compile-00FFA3?style=for-the-badge&logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/R%26D-Python%203%20stdlib-3776AB?style=for-the-badge&logo=python&logoColor=white)](rnd/README.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg?style=for-the-badge)](#-license)
[![Stars](https://img.shields.io/github/stars/printezy247/EzyEA?style=for-the-badge&logo=github&logoColor=white)](https://github.com/printezy247/EzyEA/stargazers)

</div>

---

## Hero Features

| | Feature | What it means |
|---|---|---|
| **🏗️** | **Zone-mapped entries** | H4 SNR → M15 high-risk zone → M3 reversal → M5 READY → CMP layers. No indicator soup, one decision chain. |
| **🧭** | **S01–S05 stage toggles** | Every refinement is an input that defaults to legacy behaviour. A/B one stage at a time — no binary swapping. |
| **📉** | **ATR-normalized geometry** | Stop/trail/arm derived from M5 ATR, frozen per position at open. Asia gold ≠ NY gold. |
| **🎯** | **Partial TP + chain trailing** | Arm → initial trail → breakeven floor → tight trail, monotonic. Partial closes route through the synchronized exit path. |
| **🛡️** | **Cent-account safety caps** | Auto scale detection (standard/cent), risk caps, margin caps, absolute lot ceiling, minimum-lot fallback approval gate. |
| **🔍** | **Built-in observability** | `InpEzyJsonEventLog` mirrors every `Log()` into JSONL. Default OFF = byte-for-byte legacy behaviour. |
| **🧪** | **CI gates a real compiler** | Every push runs actual MetaEditor 5 under Wine (0 errors / 0 warnings required) plus a brace/paren tokenizer pass. |
| **📊** | **Offline dashboard** | Any EA CSV + JSONL → self-contained `dashboard.html`. No server, no deps, no telemetry. |
| **🔗** | **Tamper-evident audit** | SHA-256 forward chain over events (`audit.py`) and an immutable SQLite ledger (`evidence_ledger.py`). |
| **🔁** | **Headless optimization** | `backtest_runner.py` drives Strategy Tester under Wine; `parameter_sweep.py` renders `.set` grids and ranks them. |

---

## ⚡ The Promise

<div align="center">
  <img src="docs/diagrams/promise.svg" alt="The Promise - Multi-Version EA, XAUUSD/BTCUSD, Prop-Firm Ready" width="100%"/>
</div>

---

## 📦 Current Build

**The refined, CI-verified EA is `src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5`.**

| Property | Value |
|---|---|
| Version | `3.190` (`#property version "3.190"`) |
| Base line | V3.176 — *not* the V3.180 parity-hardened branch |
| Size | 14,138 lines |
| Inputs | 301 — 295 V3.190 + 4 BTC guards + 2 R&D logging |
| Compile status | Clean in CI — real MetaEditor, 0 errors / 0 warnings |
| Symbols | BTCUSD (defaults tuned), XAUUSD via `EzyMap_V3_190_STAGE*.set` |
| Timeframes | H4 bias → M15 zone → M3 reversal → M5 READY |
| Invariants | `GetTickCount64()` appears exactly once (inside `NowMs()`); `MQL_TESTER` branch count unchanged at 11 |

### S01–S05 stages

| Stage | Input | Change |
|---|---|---|
| **S01** | `InpTrailArmPips` | Trail arm decoupled from trail distance; monotonic 3-phase trail. |
| **S02** | `InpUsePartialTakeProfit` | Partial TP at fixed pips, remainder rides breakeven+offset. |
| **S03** | `InpUseATRGeometry` | Stop/trail/arm from M5 ATR, floored and ceilinged, frozen per position. |
| **S04** | `InpRequireTouchConfirmation` | M1 close-inside-zone or stall confirmation; timeout falls back to market and logs the miss. |
| **S05** | `InpScaleInOnConfirmation` | Smaller initial layer count; extra layers only when green by N×ATR. |

Every stage `.set` is **cumulative** and lists **only** the S01–S05 inputs — load it *on top* of your working set so all other inputs keep their values.

---

## 🎯 Architecture

<div align="center">
  <img src="docs/diagrams/architecture.svg" alt="EA Architecture - Signal Engine, Entry Logic, Risk Management, Position Sizing, Execution" width="100%"/>
</div>

```
H4 SNR  →  M15 HIGH RISK ZONE  →  M3 REVERSAL  →  M5 READY  →  CMP LAYERS
                                                                    │
                          ┌─────────────────────────────────────────┤
                          ▼                                         ▼
                 RISK & SIZING                              EXIT GEOMETRY
       cent-aware caps, margin guard,            arm → trail → BE floor → tight trail
       minimum-lot approval path                 partial TP, scale-in on strength
                          │                                         │
                          └──────────────► OBSERVABILITY ◄──────────┘
                                   JSONL events · dashboard · audit chain
```

### Legacy V2 pipeline stages

| Stage | Component | Purpose |
|---|---|---|
| **Stage 0** | Baseline | Raw signal generation |
| **Stage 1** | Session Filter | London/NY/Asian session logic |
| **Stage 2** | Session Volume | Volume confirmation per session |
| **Stage 3** | Zone Quality | High-probability zone filtering |
| **Stage 4** | Trigger Refined | Precise entry timing |
| **Stage 5** | Fixed Exit | TP/SL + trailing logic |

---

## 🗂️ Repository Structure

```
EzyEA/
├── src/MQL5/
│   ├── EzyMap_V3_190_REFINED_BTCUSD.mq5    # PRIMARY — CI-compiled, 14,138 lines
│   └── Include/EzyMap/                     # Reusable MQL5 library (any EA can #include)
│       ├── EzyMap_EventLib.mq5             #   JSONL event logger (EA_EVENT_SCHEMA)
│       ├── EzyMap_RiskLib.mq5              #   Margin-aware position sizing
│       ├── EzyMap_DashboardLib.mq5         #   On-chart dashboard panel
│       └── EzyMap_WebhookLib.mq5           #   WebRequest() POST → rnd/server
├── rnd/                                    # R&D observability tooling (Python 3 stdlib)
│   ├── tools/                              #   analyze, ingest, review_gate, audit,
│   │                                       #   evidence_ledger, live_monitor,
│   │                                       #   backtest_runner, parameter_sweep
│   ├── server/                             #   webhook_receiver.py + FastAPI variant
│   ├── schema/                             #   EA_EVENT_SCHEMA.md, EA_TRADE_SCHEMA.md
│   ├── tests/self_check.py                 #   stdlib asserts → PASS
│   └── README.md
├── docs/
│   ├── diagrams/                           #   hero / promise / versions / architecture SVGs
│   └── assets/footer.svg
├── .github/workflows/ci.yml                # Brace check → MetaEditor compile → backtest → review
├── *.set                                   # 26 tuned parameter files
├── *.mq5                                   # 30 legacy versioned EA archives (root)
├── *_CHANGES.md                            # Per-version changelogs
├── AGENTS.md                               # Autonomous agent operating manual
└── rnd/README.md                           # R&D tooling usage docs
```

---

## ⚙️ Optimized `.set` Files (26)

| Family | Files | Notes |
|---|---|---|
| `EzyMap_V3_190_STAGE0..5` | 6 | XAUUSD — cumulative S01–S05 |
| `EzyMap_V3_190_BTCUSD_STAGE0..5` | 6 | BTCUSD geometry (stop 120p, trail 25/40p, partial 45p) |
| `EzyMap_V2_0_STAGE0..5` | 6 | Zone Quality baseline → fixed exit |
| `EzyMap_V2_1a_STAGE0/SESSION/SESSION_VOL` | 3 | Session + volume filter |
| `EzyMap_V2_1b_STAGE0_BASELINE`, `FULL` | 2 | Trigger refinement |
| `EzyMap_V2_2_BTCUSD_DIAGNOSTIC`, `RECOMMENDED`, `STAGE0` | 3 | Crypto adaptation |

> Load via MT5 → Expert Advisor properties → Inputs → Load. Stage sets are overlays, not full configs.

---

## 🧪 Quick Start

```bash
# 1. Clone
git clone https://github.com/printezy247/EzyEA.git

# 2. Copy EA + includes
cp -r src/MQL5/EzyMap_V3_190_REFINED_BTCUSD.mq5 ~/MQL5/Experts/
cp -r src/MQL5/Include/EzyMap                ~/MQL5/Include/

# 3. Compile in MetaEditor 5 (F7)

# 4. Strategy Tester (Ctrl+R): pick EA + symbol, load EzyMap_V3_190_BTCUSD_STAGE0_BASELINE.set

# 5. Baseline first, then STAGE1 → STAGE5 one at a time (cumulative)
```

**Recommended test setup**

| Setting | Value |
|---|---|
| Timeframe | M5 or M15 |
| Period | 2023–2025, including high-volatility events |
| Spread | Raw/ECN typical (20–50 pts XAUUSD) |
| Deposit | $10,000 (prop-firm standard) |
| Risk | 1–2% per trade |

### R&D loop

```bash
# Export the EA CSV report + JSONL event log from the tester, then:
python3 rnd/tools/analyze.py \
    --csv "EzyMap_Scalp_Mastery_V3_190_Refined_Report.csv" \
    --events "EzyMap_V3_190_BTCUSD_Events_*.jsonl" \
    --title "EzyMap V3.190 — BTCUSD" --ea-name "EzyMap V3.190" \
    --out rnd/out
# Open rnd/out/dashboard.html — no server needed.

# Human review gate before approving the build
python3 rnd/tools/review_gate.py --csv ... --events ... --ea-name "EzyMap V3.190" \
    --prompt "Review this EA build?"

# Verify the tooling itself
python3 rnd/tests/self_check.py   # → rnd self-check: PASS
```

See `rnd/README.md` for the full CLI reference (ingest, audit, ledger, live monitor, sweeps, webhooks).

---

## 🔬 R&D Tooling (11 stdlib tools, zero pip installs)

| Tool | Purpose |
|---|---|
| `rnd/tools/analyze.py` | Any EA CSV + JSONL → `summary.json` + self-contained `dashboard.html` |
| `rnd/tools/ingest_mt5.py` | MT5 HTML/XML/CSV tester report → normalized JSON |
| `rnd/tools/review_gate.py` | Post-build performance gate (human `y/n`; `--no-input` for CI, non-blocking) |
| `rnd/tools/audit.py` | SHA-256 forward-chained tamper-evident JSONL log |
| `rnd/tools/evidence_ledger.py` | Immutable SQLite forensic ledger (`init`/`append`/`verify`/`query`) |
| `rnd/tools/live_monitor.py` | Read-only PyMtApi5 stream from a local terminal (exits 3 cleanly) |
| `rnd/tools/backtest_runner.py` | Headless Strategy Tester under Wine (exits 2 without terminal) |
| `rnd/tools/parameter_sweep.py` | Freqtrade-style grid sweep → `_top.csv` + `_best.txt` |
| `rnd/tools/simulate_mt5_events.py` | End-to-end pipeline test with synthetic events |
| `rnd/server/webhook_receiver.py` | Zero-dep HTTP receiver for MT5 `WebRequest()` |
| `rnd/server/webhook_receiver_fastapi.py` | FastAPI/OpenAPI variant (needs `fastapi` + `uvicorn`) |

---

## 🚦 CI Pipeline

`.github/workflows/ci.yml` — four jobs:

1. **verify** — tokenizer-aware brace/paren/bracket balance across every `.mq5`.
2. **compile** — real MetaEditor 5 under Wine (`psyb0t/mql-compiler`), `--werror`. Cached prefix.
3. **backtest** — best-effort headless run; skips cleanly when `MT5_DIR` is unset.
4. **review** — review gate on the uploaded backtest artifact, `continue-on-error: true`, artifacts retained 30 days.

---

## 📈 Key Metrics to Monitor

| Metric | Gate | Notes |
|---|---|---|
| **Sample size** | ≥ 30 trades | `analyze.py` flags `sample_gate_pass`, `FAIL (&lt;30)` below |
| **Profit Factor** | > 1.5 | Higher = more robust |
| **Max Drawdown** | < 10% | Prop-firm limit typically 5–10% |
| **Win Rate** | 45–55% | With RR > 1.5 |
| **Recovery Factor** | > 3.0 | Net profit / max DD |
| **Guard blocks** | Monitored | `GUARD_*` event codes auto-counted in the dashboard |

---

## 📝 Version Highlights

| Version | Key innovation |
|---|---|
| **V1 / V1.1** | Core trend-following logic for Gold; V1.1 adds V3 hybrid virtual-trail exit |
| **V2** | 5-stage Zone Quality pipeline + Session Volume |
| **V2.1b** | Fixed Exit test + trigger refinement |
| **V2.2** | BTCUSD adaptation with diagnostic passes |
| **V3 Fresh** | Synchronized base, governors, trail SL (21/7, 24/13) |
| **V3.116 / V3.126 / V3.140** | Fresh V2/V3/V4 ports — XAUUSDsc + BTCUSD |
| **V3.176** | Base of the current line: synchronized live exit, SL21/TRAIL7 |
| **V3.184** | Zero-conf-level entries blocked, no entry governors, SL24/TRAIL13 |
| **V3.190** | ★ **Current.** S01–S05 exit geometry + entry timing; BTCUSD port CI-compiled clean |
| **V4** | Advanced unified logic (near-verbatim V3.104 reference port) |
| **EzyScalp V1/V2** | High-frequency SND scalper for Gold |
| **EzyMap V5** | SND scalper experiment |

<div align="center">
  <img src="docs/diagrams/versions.svg" alt="EA Versions - V1 Foundation, V2 Zone Quality, V2.1b Precision, V2.2 BTCUSD, V3 Fresh Series, V4 & EzyScalp" width="100%"/>
</div>

---

## 🗺️ Roadmap

### ✅ Shipped
- [x] Real MetaEditor compile in CI — 0 errors / 0 warnings on the primary EA
- [x] JSONL event log inside the EA (default OFF) + `EzyMap_EventLib` include
- [x] Offline analyzer + self-contained HTML dashboard
- [x] MT5 HTML/XML report ingestion
- [x] SHA-256 forward-chained audit log
- [x] Immutable SQLite evidence ledger
- [x] Optional read-only live monitor
- [x] Post-build review gate, wired to the CI backtest artifact
- [x] MQL5 include library (event / risk / dashboard / webhook)
- [x] Headless backtest runner under Wine
- [x] Parameter sweep CLI, offline and `--run-backtests`
- [x] Webhook receiver — stdlib **and** FastAPI variants
- [x] V3.190 S01–S05 stages, XAUUSD + BTCUSD `.set` sets

### 🔜 Next
- [ ] **Validate `parameter_sweep.py --run-backtests` on a real MT5/Wine host** — CLI path is implemented but no terminal has been available; `backtest_runner.py` exits 2 cleanly. *This is the top blocker.*
- [ ] Sweep integration test in `rnd/tests/self_check.py` covering `.set` rendering + grid expansion
- [ ] Emit remaining `EA_TRADE_SCHEMA.md` fields from the EA itself (price levels, MFE/MAE are consumed by the analyzer but still file-side instrumentation)
- [ ] Wire the CI review gate to a cached reference run so it is meaningful on PRs
- [ ] S01–S05 stage-by-stage backtest results published per symbol

### 💡 Later
- [ ] On-chart dashboard card consuming live analyzer metrics
- [ ] Weighted multi-signal scoring (MoniGoMani pattern) as an optional layer
- [ ] Multi-symbol dispatch from one EA instance
- [ ] Regression suite pinning baseline metrics so a stage toggle cannot silently degrade results

---

## 📚 Documentation

| File | Contents |
|---|---|
| `AGENTS.md` | Autonomous agent operating manual — layout, CLI contract, checklists, git policy |
| `rnd/README.md` | Full R&D tooling usage |
| `rnd/docs/RND_FINDINGS.md` | 13 researched repos, verdicts, adopted patterns |
| `rnd/schema/EA_EVENT_SCHEMA.md` | Event contract (`ts, symbol, magic, code, msg`) |
| `rnd/schema/EA_TRADE_SCHEMA.md` | Trade contract (prices, lots, PnL, MFE/MAE, tags) |
| `V3_190_CHANGES.md` | S00–S05 design notes, test order |
| `V3_190_BTCUSD_CHANGES.md` | BTC geometry table + compile record |
| `V2_0_CHANGES.md`, `V2_1a_CHANGES.md`, `V2_1b_CHANGES.md`, `V2_2_BTCUSD_CHANGES.md` | Pipeline history |
| `EzyScalp_XAUUSD_FRESH_V1_README.md`, `EzyScalp_XAUUSD_FRESH_V2_README.md` | Scalper docs |

---

## ⚠️ Disclaimer

**Educational & research purposes only. Not financial advice.**

- Past performance ≠ future results. No live-track-record claim is made here.
- Backtest every stage change; a stage `.set` is an A/B experiment, not a recommendation.
- Test thoroughly on demo before any live or prop-firm deployment.
- Prop-firm rules vary — verify compliance (drawdown, news, holding time) yourself.
- High leverage = high risk. The author is not liable for trading losses.

---

## 🤝 Contributing

1. Fork the repo.
2. Branch: `git checkout -b feat/new-stage`
3. Add `.mq5` + `.set` + `CHANGES.md`. Every new input **must default to existing behaviour** and carry a comment stating the old behaviour and the recommended value.
4. `python3 rnd/tests/self_check.py` must print `PASS`; CI compile must be warning-free.
5. Open a PR; squash-merge; delete the branch.

---

## 📄 License

MIT — free for personal and commercial use. Adopted *patterns* from the researched repos (SHA-256 audit chains, Wine compile toolchain, hyperopt sweeps) are re-implemented here; no proprietary code from `Opselon/NexusTradingForexBot` or any other reviewed repo is included.

---

<div align="center">
  <img src="docs/assets/footer.svg" alt="printezy · EzyEA" width="400"/>
  <br><br>
  <sub>Multi-version MT5 EAs for Gold &amp; Bitcoin, with the observability tooling to prove what they did.</sub>
</div>
