# Generic EA Trade / Position Schema

Expanded contract for **trade records** (companion to the event schema in
`EA_EVENT_SCHEMA.md`). Any MT5 EA can emit one JSON line per closed trade
using these fields. The analyzer (`analyze.py`) and ingestion tools consume
this schema, so a dashboard can be built for **any EA you refine**.

## One JSON object per trade (JSONL)

```json
{
  "id": "T-20260115-001",
  "ticket": 12345678,
  "symbol": "BTCUSD",
  "magic": 2475176,
  "direction": "BUY",
  "open_time": "2026-01-15T08:30:00Z",
  "close_time": "2026-01-15T09:45:00Z",
  "open_price": 67120.50,
  "close_price": 67250.00,
  "lots": 0.10,
  "pnl": 129.50,
  "commission": -3.50,
  "swap": -1.20,
  "tax": 0.0,
  "net_pnl": 124.80,
  "capture_pct": 45.0,
  "sl": 66900.0,
  "tp": 67400.0,
  "max_favorable": 67350.0,
  "max_adverse": 66950.0,
  "duration_minutes": 75,
  "bars_in_trade": 3,
  "setup_id": "S4",
  "stage": "V3_190",
  "event_code": "ENTRY",
  "tags": ["zone_quality_high", "session_ny"],
  "broker": "ICMarkets",
  "account": "demo-12345",
  "server": "ICMarkets-Demo"
}
```

## Field reference

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes | Stable trade id (EA-generated or ticket-based) |
| `ticket` | integer | yes | MT5 order/ticket number |
| `symbol` | string | yes | Traded symbol |
| `magic` | integer | yes | EA magic number |
| `direction` | string | yes | `BUY`, `SELL`, `BUY_LIMIT`, `SELL_LIMIT`, `BUY_STOP`, `SELL_STOP` |
| `open_time` / `close_time` | string (ISO-8601 UTC) | yes | Open / close timestamps |
| `open_price` / `close_price` | number | yes | Fill prices |
| `lots` | number | yes | Volume |
| `pnl` | number | yes | Gross profit/loss (price × lots × tick value) |
| `commission` | number | no | Commission charged |
| `swap` | number | no | Swap/rollover charged |
| `tax` | number | no | Tax withheld |
| `net_pnl` | number | no | `pnl - commission - swap - tax` (analyzer uses net if present, else pnl) |
| `capture_pct` | number | no | % of theoretical move captured |
| `sl` / `tp` | number | no | Stop-loss / take-profit prices |
| `max_favorable` / `max_adverse` | number | no | MFE / MAE in price terms |
| `duration_minutes` | integer | no | Trade lifetime |
| `bars_in_trade` | integer | no | Bars elapsed while open |
| `setup_id` | string | no | Setup / signal id (cross-ref with events) |
| `stage` | string | no | EA version / stage set (e.g. `STAGE0`..`STAGE5`) |
| `event_code` | string | no | Related event code |
| `tags` | list[string] | no | Free-form tags (e.g. `news_filter`, `high_vol`) |
| `broker` / `account` / `server` | string | no | Broker identification (for reproducibility) |

## How an MT5 EA emits it

In `OnTradeTransaction()` / `OnDeinit()`, write one line per closed deal to
`Common\Files\<EAName>_Trades_<Symbol>.jsonl`:

```mql5
void WriteTradeRecord(TradeRecord &t) {
   string line = StringFormat(
      "{\"id\":\"%s\",\"ticket\":%d,\"symbol\":\"%s\",\"magic\":%d,"
      "\"direction\":\"%s\",\"open_time\":\"%s\",\"close_time\":\"%s\","
      "\"open_price\":%.2f,\"close_price\":%.2f,\"lots\":%.2f,\"pnl\":%.2f,"
      "\"commission\":%.2f,\"swap\":%.2f,\"net_pnl\":%.2f,\"setup_id\":\"%s\","
      "\"stage\":\"%s\"}\n",
      t.id, t.ticket, _Symbol, MagicNumber, t.direction,
      t.open_time, t.close_time, t.open_price, t.close_price,
      t.lots, t.pnl, t.commission, t.swap, t.net_pnl,
      t.setup_id, EAStage);
   int fh = FileOpen(FileName, FILE_CSV|FILE_WRITE|FILE_COMMON);
   if (fh > 0) {
      FileSeek(fh, 0, FILE_END);
      FileWriteString(fh, line);
      FileClose(fh);
   }
}
```

## Pipeline

```
EA writes trade JSONL  ──►  ingest_mt5.py (normalizes to trade schema)
                                              │
                                              ▼
                                  analyze.py --csv --normalized --events
                                              │
                                              ▼
                                  summary.json + dashboard.html
                                              │
                                              ▼
                                  audit.py append --in trades.jsonl
                                  audit.py verify --in chain.jsonl   (tamper detect)
```

The analyzer's `metrics()` computes win rate, profit factor, expectancy,
max drawdown, and sample-size gate (≥30 trades) from `net_pnl` (falls back
to `pnl`). The dashboard renders one card per stage/EA.

## Relation to event schema

`EA_EVENT_SCHEMA.md` = lifecycle events (READY, ENTRY, CLOSE, GUARD_*, ...).
This trade schema = closed-position P&L records. They share `symbol`,
`magic`, `ticket`/`id`, and `event_code` so events and trades can be joined
by the analyzer or an AI agent for forensic replay.
