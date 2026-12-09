#!/usr/bin/env bash
# run_webhook_receiver.sh — start the EzyEA zero-dep webhook receiver.
#
# Starts rnd/server/webhook_receiver.py (stdlib only, no pip install) and
# tails the event log so you can watch MT5 EA events arrive in real time.
#
# Usage:
#   ./rnd/tools/run_webhook_receiver.sh [--port 8080] [--out rnd/out/webhook_events.jsonl] [--chain rnd/out/webhook_chain.jsonl]
#
# MT5 EA side (MQL5, via EzyMap_WebhookLib.mq5):
#   input bool   InpEzyWebhookEnabled = true;
#   input string InpEzyWebhookURL     = "http://127.0.0.1:8080/event";
#   hook.Init(InpEzyWebhookURL, MagicNumber, InpEzyWebhookEnabled);
#   hook.Post("ENTRY", "ticket=123 buy 0.10 @ 67120");
#
# Then open a browser to the dashboard produced by:
#   python3 rnd/tools/analyze.py --events rnd/out/webhook_events.jsonl --out rnd/out --title "Live EA — BTCUSD"

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
RECEIVER="$REPO/rnd/server/webhook_receiver.py"

PORT="8080"
OUT="rnd/out/webhook_events.jsonl"
CHAIN="rnd/out/webhook_chain.jsonl"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --out)  OUT="$2";  shift 2 ;;
    --chain) CHAIN="$2"; shift 2 ;;
    -h|--help)
      sed -n '1,40p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

mkdir -p "$(dirname "$OUT")" "$(dirname "$CHAIN")"

cd "$REPO"
echo "Starting EzyEA webhook receiver on http://127.0.0.1:$PORT"
echo "  event log : $OUT"
echo "  audit chain: $CHAIN"
echo "  Ctrl+C to stop"
echo

python3 "$RECEIVER" --host 127.0.0.1 --port "$PORT" --out "$OUT" --chain "$CHAIN"
