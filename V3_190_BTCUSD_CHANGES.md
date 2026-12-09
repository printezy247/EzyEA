# EzyMap V3.190 BTCUSD — Refined BTC Adaptation

**Base:** `EzyMap_V3_190_REFINED.mq5` (V3.190 line, NOT the V3.180 parity-hardened branch).
**Output:** `EzyMap_V3_190_REFINED_BTCUSD.mq5` (14,034 lines, 299 inputs — 295 V3.190 + 4 BTC guards).

## ⚠️ Read this before testing
This is a port, not a drop-in. V3.180 P01–P13 parity fixes were never present in the ancestor and are still absent. `NowMs()` and `TradeRetcodePartial()` here are the V3.190 implementations. `ApplyUniversalRiskCap()` / `SetupRiskDistance()` do not exist in this line; duties live in `CapSetupVolumeForCentSafety()` and `CapVolumeForStandardRiskGuard()`.

**Compiled clean** by real MetaEditor in CI (0 errors / 0 warnings). 301 inputs (295 V3.190 + 4 BTC guards + 2 R&D logging inputs), all unique; `GetTickCount64()` appears exactly once inside `NowMs()`; `MQL_TESTER` count unchanged at 11.

## What changed (BTC geometry defaults)
BTCUSD strategy pip = 1 point (per `StrategyPipSize()` when `IsBTC()`). All distances below are in pips = price points.

| input | XAU default | BTC default | reason |
|---|---|---|---|
| InpPresetStopLossPips | 21.0 | 120.0 | ≈1.2% of 60k; inside noise below that |
| InpTrailingDistancePips | 7.0 | 25.0 | |
| InpScalpStopPips | 20.0 | 90.0 | |
| InpIntradayStopPips | 35.0 | 220.0 | |
| InpSwingStopPips | 70.0 | 480.0 | |
| InpConfluenceTolerancePips | 70.0 | 150.0 | |
| InpMaximumZoneRangeATR | 1.80 | 2.40 | BTC ranges wider |
| InpSnrFrontRunPips | 10.0 | 30.0 | |
| InpEntryTouchTolerancePips | 5.0 | 12.0 | |
| InpZeroConfTouchTolerancePips | 9.0 | 20.0 | |
| InpZeroConfClusterTolerancePips | 9.0 | 20.0 | |
| InpLiveLimitGeometryExtensionPips | 20.0 | 60.0 | |
| InpTrailArmPips | 7.0 | 25.0 | |
| InpTrailInitialDistancePips | 7.0 | 40.0 | |
| InpTrailTightDistancePips | 7.0 | 25.0 | |
| InpBreakevenLockAtPips | 9.0 | 30.0 | |
| InpBreakevenLockOffsetPips | 1.0 | 5.0 | |
| InpPartialTPPips | 11.0 | 45.0 | |
| InpATRStopFloorPips | 12.0 | 55.0 | |
| InpATRStopCeilingPips | 35.0 | 260.0 | |
| InpATRTrailFloorPips | 5.0 | 15.0 | |
| InpTouchStallMaxExtendPips | 2.0 | 5.0 | |
| InpTouchConfirmTimeoutSec | 45 | 60 | |
| InpScaleInTriggerATRMult | 0.50 | 0.40 | |
| InpScalpTargetMin/MaxPoints | 15/80 | 60/400 | |
| InpIntradayTargetMin/MaxPoints | 60/250 | 250/1200 | |
| InpSwingTargetMin/MaxPoints | 180/800 | 800/3500 | |

`InpATRStopMultiplier`, `InpATRTrailMultiplier`, `InpATRArmMultiplier`, `InpATRPeriod`, `InpATRTimeframe` unchanged (1.60 / 0.55 / 0.35 / 14 / M5). `InpPresetStopLossPips` is still the source for sizing via `ResolvedPresetStopPips()`.

## New BTC-specific win-rate levers (default OFF = V3.190 behaviour)
1. `InpBTCHighVolatilityGuard` (bool, default false) + `InpBTCMaxATRPercent` (double, default 6.0). Blocks new entries when the 14-period M5 ATR of the session exceeds N% of price. BTC's 24h range can be 4-8%; a 120-pip stop sits inside the noise in those regimes. Gates every entry route (market, limit, stop, direct zero-conf, scale-in) because all of them funnel through `ScaleInAllowed()`. Its ATR comes from a dedicated `iATR(PERIOD_M5)` handle, so it armed and effective independently of S03 — before the fix it read `CurrentGeometryATR()`, which is hard-zeroed whenever S03 is off, so the guard could never block anything in Stages 0–3. A missing or unseeded ATR disables the block for that check rather than suppressing entries forever.
2. `InpBTCMinConfirmationBars` (int, default 1). Requires the S04 touch-confirmation M1 close to survive this many additional M1 bars before deploying. Default 1 = V3.190 S04. RECOMMENDED 2 for BTC (reduces fakeout fills from single-bar sweeps).
3. `InpBTCUseSessionFilter` (bool, default false). Restricts arming to London 08-12 and NY 13-17 **UTC**. The window hours are read from `TimeTradeServer()` (epoch UTC), not `TimeCurrent()`, so the filter does not silently shift with the chart's configured timezone. Off by default to preserve frequency.

Every guard defaults to OFF so `STAGE0_BASELINE` reproduces V3.190 BTC-default behaviour byte-for-byte. Flip one at a time for an honest A/B.

Note: the high-volatility guard needed more than its input declaration. It carries its own `iATR(PERIOD_M5)` handle + cache (`RefreshBTCGuardATR()` / `CurrentBTCGuardATR()`), because sharing the S03 geometry cache would make it a no-op whenever `InpUseATRGeometry` is off — i.e. in Stages 0–3, exactly where the guard matters most. This implementation detail is over and above the original 4-input description. The session filter likewise reads `TimeTradeServer()` (UTC epoch) instead of `TimeCurrent()` so the London/NY windows do not shift with the chart timezone.

Stage-set sanity (verified against the 299-input inventory): each `.set` lists 33 valid, type-correct keys, and each stage differs from the previous one by exactly one master switch — S1 `InpUseBreakevenLock`, S2 `InpUsePartialTakeProfit`, S3 `InpUseATRGeometry`, S4 `InpRequireTouchConfirmation`, S5 `InpScaleInOnConfirmation` — all with the new BTC distance defaults already baked into the base file.

## What did NOT change
- Symbol detection: `IsBTC()` already matches BTC/XBT; `StrategyPipSize()` already returns `MathMax(1.0, _Point)` for BTC. No new branch.
- Live XAU protection parity: `IsLiveXAUUSDscProtectionChart()` returns false on BTC, so the live XAU spread/cushion padding is skipped — correct for BTC.
- Cent-account path: unchanged; `InpLiveCent*` inputs still govern. BTC on a cent broker uses the same `EZY_ACCOUNT_AUTO` detection.
- No new `MQL_TESTER` branches. Count stays 11, all pre-existing.

## Win-rate framing (per backtest-expert skill)
Win rate is a reported metric, not a decision metric. Evaluate by expectancy + profit factor, not hit rate. A strategy that raises win rate by trimming winners (or easing the SL) shows a falling average win — the exact trade-off the V3.190 changelog warns about for S02 partial TP.

Realistic levers for BTC win rate, in priority order:
1. Entry selectivity (S04 confirmation + `InpBTCMinConfirmationBars`) — fewer fakeout fills.
2. Regime filter (`InpBTCHighVolatilityGuard`) — skip the noise regimes.
3. Session filter (`InpBTCUseSessionFilter`) — only trade clean microstructure.

Do NOT raise win rate by widening `InpPartialTPPercent` or lowering `InpPartialTPPips`: that books more small wins and silently cuts the runner, which the partial-TP accounting cannot distinguish (see V3.190 review item 4).

## Backtest protocol (backtest-expert)
- Minimum 30 trades per stage before any verdict. Below that = noise, not edge.
- Plateaus, not peaks: re-run each stage at 50/75/100/125/150% of its new distance. If the optimum is a single number, it's curve-fit (failed_tests.md Pattern 1).
- Pessimistic friction: BTC slippage is 2-4x XAU in normal hours and much wider in spikes. Run once at broker-typical, once at 2x.
- Regime split: 2022 bear / 2023 base-build / 2024. Require acceptable (not best) performance in all three.
- Sample-size gate: if a stage drops trade count below 30, the stage failed regardless of win rate.

## Verification performed
| Check | Result |
|---|---|
| Brace / paren / bracket balance (strings + comments excluded) | 839/839 · 5537/5537 · 1010/1010 |
| New inputs forward-declared | All 4 declared in the same `input` block, each with an `=` default |
| Duplicate input names | 0 (299 total) |
| Duplicate top-level function definitions | 0 |
| `GetTickCount64` confined to `NowMs()` | 1 occurrence |
| No new `MQL_TESTER` branches | 11, unchanged from base |
| Session window clock | `TimeTradeServer()` (UTC epoch) with a `TimeCurrent()` fallback, so London/NY hours do not shift with chart timezone |
| High-vol ATR source independent of S03 | Dedicated `iATR(PERIOD_M5)` handle created in `OnInit` when the guard is on; refreshed at most once per M5 close; released in `OnDeinit`; guard is a no-op (never a positive block) while ATR is unavailable |
| All 4 new inputs default OFF/neutral | yes — STAGE0_BASELINE reproduces V3.190 BTC-default behaviour |
| Compiles in MetaEditor | PASS — real MetaEditor 5.0.0.6380 in CI, 0 errors / 0 warnings |

## Test order
Run `EzyMap_V3_190_BTCUSD_STAGE0_BASELINE.set` first and keep its report. Each subsequent `.set` is cumulative (STAGE3 = S1+S2+S3+S4+S5 plus BTC guards off). Load on top of your working set — they only list the V3.190 + BTC inputs, so every other setting keeps its current value. Flip the four BTC guards one at a time AFTER STAGE5 is stable.

## R&D tooling (2026-12-09)
Two new inputs, both default OFF (STAGE0 baseline unchanged):
- `InpEzyJsonEventLog` — mirrors every `Log()` call to a JSONL file in
  `Common\Files` with UTC timestamp, symbol, magic, stable event code and
  message. Enables offline analysis by any AI agent without touching MT5.
- `InpEzyJsonEventLogPrefix` — filename prefix.

Offline analyzer/dashboard, MT5 report ingest, SHA-256 audit chain and optional
read-only live monitor live under `rnd/`. See `rnd/README.md` and
`rnd/docs/RND_FINDINGS.md` for the 13-repo research verdict and usage.
Self-check: `python3 rnd/tests/self_check.py` -> PASS.
