# Generic EA Event Schema

Any MT5 EA (not just EzyMap) can emit one JSONL line per significant event using
this contract. The R&D analyzer (`rnd/tools/analyze.py`), live monitor, and
audit chain all consume this schema, so a dashboard can be built for **any EA you refine**.

## Format

One JSON object per line (JSONL), written to a file such as
`Common\Files\<EAName>_Events_<Symbol>_<UTCtimestamp>.jsonl`.

## Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `ts` | string (ISO-8601 UTC) | yes | Event timestamp, e.g. `2026-01-15T08:30:00Z` |
| `symbol` | string | yes | Traded symbol, e.g. `BTCUSD`, `XAUUSD` |
| `magic` | integer | yes | EA magic number (identifies which EA produced the event) |
| `code` | string | yes | Stable event code. Survives log-text rewording. See codes below. |
| `msg` | string | yes | Human-readable description |

## Recommended event codes (stable, EA-agnostic)

| Code | Meaning |
|---|---|
| `READY` | EA initialized / attached to chart |
| `ENTRY` | New position opened |
| `CLOSE` | Position closed (full or partial) |
| `PARTIAL_TP` | Partial take-profit hit |
| `SCALE_IN` | Additional entry added |
| `TRAIL_ARM` | Trailing stop activated |
| `BE_LOCK` | Break-even / stop moved to cost |
| `GUARD_*` | Any guard/block (high vol, session, spread, risk cap, etc.) |
| `RECONCILE` | EA reconciled state with terminal |
| `INFO` | Informational / diagnostic |

Codes beginning with `GUARD_` are auto-counted as guard blocks in the dashboard.

## Example line

```json
{"ts":"2026-01-15T08:30:00Z","symbol":"BTCUSD","magic":2475176,"code":"ENTRY","msg":"ticket=12345 buy 0.10 @ 67120.50"}
```

## How an MT5 EA emits it

In MQL5, append one line per `Log()` call:

```mql5
void LogEvent(string code, string msg) {
   string line = StringFormat(
      "{\"ts\":\"%s\",\"symbol\":\"%s\",\"magic\":%d,\"code\":\"%s\",\"msg\":\"%s\"}\n",
      TimeToString(TimeCurrent(), TIME_DATE|TIME_MINUTES|TIME_SECONDS),
      _Symbol, MagicNumber, code, msg);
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
EA emits JSONL events  ──►  analyze.py --events events.jsonl --csv report.csv
                                              │
                                              ▼
                                  summary.json + dashboard.html (any browser)
                                              │
                                              ▼
                                  audit.py append --in events.jsonl --out chain.jsonl
                                  audit.py verify --in chain.jsonl   (tamper detection)
```

The same schema is consumed by `rnd/tools/live_monitor.py` (PyMtApi5 stream from a
local MT5 terminal) and `rnd/tools/ingest_mt5.py` (MT5 HTML/XML → normalized JSON).
