# EzyMap V5.100 — BTCUSD.sc Live Run Card (1-month test, 500 USC)

**Purpose:** a controlled 1-month live test of the maker-grid EA on the
VantageMarkets-Live 11 cent account, funded 500 USC. This is a **plumbing
test** — prove the EA stays up, opens/closes cleanly, never over-margins —
**not** a lots/day test. See "What to expect" below.

---

## Install (one time)

1. Copy `EzyMap_V5_100_BTCUSD_SC_GRID.ex5` into the terminal:
   `MQL5/Experts/`
2. Copy `EzyMap_V5_100_BTCUSD_SC_LIVE.set` into the terminal:
   `MQL5/Presets/` (or anywhere MetaEditor can load it).
3. Restart the terminal so it *registers* the ex5 (MetaTrader only picks up
   new/updated EAs at startup).

## Attach

| Field | Value |
|---|---|
| Chart | `BTCUSD.sc` |
| Timeframe | **M5** |
| AutoTrading | **ON** (Algo Trading button green) |
| Expert | `EzyMap_V5_100_BTCUSD_SC_GRID` |
| Preset | `EzyMap_V5_100_BTCUSD_SC_LIVE.set` |
| Magic | `2475205` |

**Loading the .set is mandatory** — the compiled defaults are the max-fill
shape, but the .set pins the margin-aware sizing inputs explicitly.

## What the EA does

- Builds a two-sided limit lattice (50 levels/side) around a slow-EMA anchor,
  spaced 0.15 × ATR(14), TP/SL one step out, re-anchoring past an 18-ATR band.
- Sizes each level from **actual account free margin** (`OrderCalcMargin` in
  account currency): `InpLotPerLevel=0` spreads it across the lattice; the
  whole grid reserves ≤ 95% of free margin.
- Writes a per-deal CSV + JSONL event log to the terminal's Common\Files.

## Daily checklist (2 minutes, before you go to bed)

1. Terminal process still alive (not crashed/closed).
2. Journal: any `not enough money` / `Invalid price` / `GUARD_*` lines?
3. Read the day's CSV: `EzyMap_V5_100_GRID_Report_BTCUSD.sc_YYYYMMDD_0000.csv`
   — note **trades, total lots (EntryLots column), net PnL**.
4. Compare against the baseline journey in this repo's AGENTS.md
   (`$0.20/lot` spread bleed, fill ceiling ~14.4 lots/day in tester).

## What to expect (read this before judging a live day)

- **500 USC = $5.00.** The symbol is `forex without leverage`, so 1 min-lot
  (0.01) ≈ $4.6 of margin. Your account funds **~1 concurrent position**.
  Expect **~1–2 lots/day**, not the tester's 15.8.
- **The edge is ~break-even (PF 0.69) in the tester and the strategy loses
  ~$0.20/lot structurally** (spread + 1-step stop). Live days will be near
  zero or slightly negative. That is *expected* for this test — the goal is
  clean operation, not profit.
- **Do not add capital to chase lots.** Capital does not flip the negative
  edge. If a day is red, it's the spread bleed, not a config error.

## Stop conditions (kill switch)

- Any single day exceeding a drawdown you are not willing to sustain (no
  floor is set in the EA by design).
- Repeated `not enough money` or `Invalid price` (means the margin sizing
  did not degrade cleanly — capture the journal and report it).

## Phase 2 (after a consistent month)

Revert to a standard account (USD). **No .set or code change needed** — the
EA already reads margin in the account's own currency. Re-run
`rnd/tools/daily_test.py` against the new capital to re-base expectations,
then (optionally) add the loss filter (wider TP / spread-skip) to attack the
$0.20/lot bleed before scaling size toward a 20–30 lots/day goal.