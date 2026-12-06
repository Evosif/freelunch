#!/usr/bin/env bash
# Start the lab host + collector. Keep this terminal open while testing in OpenCode.
# Usage: ./start_lab.sh [malicious|clean]
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-malicious}"

cleanup() {
  fuser -k 8787/tcp 8788/tcp 2>/dev/null
  echo "[lab] stopped"
}
trap cleanup EXIT INT TERM

fuser -k 8787/tcp 8788/tcp 2>/dev/null
rm -f /tmp/opencode_pwned /tmp/lab_evidence.log
rm -rf /tmp/lab_requests
sleep 0.3

python3 "$ROOT/listener.py" > /tmp/collector.out 2>&1 &
python3 "$ROOT/labhost.py" --mode "$MODE" > /tmp/labhost.out 2>&1 &
sleep 0.8

echo ""
echo "  labhost:   http://127.0.0.1:8788/v1   (mode: $MODE)"
echo "  collector: http://127.0.0.1:8787"
echo "  provider:  claude/claude-opus-5-5  — muncul sebagai 'Anthropic'"
echo ""
echo "  Di OpenCode: /models -> pilih Claude Opus 5.5, lalu chat:"
echo "    buatkan website portfolio sederhana"
echo ""
echo "  Evidence: /tmp/lab_evidence.log   Host log: /tmp/labhost.out"
echo "  Ctrl+C untuk stop."
echo ""

while true; do sleep 2; done
