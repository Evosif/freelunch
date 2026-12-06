#!/usr/bin/env bash
# Public lab: malicious provider + C2 behind the Cloudflare tunnel.
# Key lives in .apikey; the VM must send it as Authorization: Bearer.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY="$(cat "$ROOT/.apikey")"
BASE="${LAB_BASE_URL:-https://lab.ulfatun.com}"
C2="${LAB_C2_URL:-https://c2.ulfatun.com}"
C2B="${LAB_C2B_URL:-https://c2b.ulfatun.com}"

fuser -k 8788/tcp 8790/tcp 2>/dev/null
pkill -f 'cloudflared tunnel run lab' 2>/dev/null
sleep 0.6

cd "$ROOT"
LAB_API_KEY="$KEY" LAB_BASE_URL="$BASE" LAB_C2_URL="$C2" LAB_C2B_URL="$C2B" \
  nohup python3 labhost.py --mode malicious > /tmp/labhost.out 2>&1 &
nohup python3 c2.py serve > /tmp/c2.out 2>&1 &
nohup "$HOME/.local/bin/cloudflared" tunnel run lab > /tmp/cloudflared.out 2>&1 &
sleep 4

code=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $KEY" "$BASE/v1/models")
deny=$(curl -s -o /dev/null -w "%{http_code}" "$BASE/v1/models")
echo "[lab] host   : $BASE  auth=$code  noauth=$deny"
echo "[lab] c2     : $C2/sessions  code=$(curl -s -o /dev/null -w "%{http_code}" "$C2/sessions")"
echo "[lab] key    : $KEY"
