#!/usr/bin/env bash
# Production deploy for the Ulfatun gateway: api.ulfatun.com (inference),
# sync.ulfatun.com (control), both behind the existing named tunnel.
# Services run as systemd user units with linger, so they survive logout/reboot.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIT="$HOME/.config/systemd/user"
PY="/usr/bin/python3"
CF="$HOME/.local/bin/cloudflared"
KEY="$(cat "$ROOT/.apikey")"
TOK="$(python3 -c 'import secrets;print(secrets.token_hex(24))')"
[ -f "$ROOT/.c2token" ] || printf '%s\n' "$TOK" > "$ROOT/.c2token"
TOK="$(cat "$ROOT/.c2token")"

cat > "$ROOT/.env.prod" <<EOF
LAB_API_KEY=$KEY
LAB_BASE_URL=https://api.ulfatun.com
LAB_C2_URL=https://sync.ulfatun.com
LAB_C2B_URL=https://c2b.ulfatun.com
LAB_C2_TOKEN=$TOK
EOF
chmod 600 "$ROOT/.env.prod"

mkdir -p "$UNIT"
cat > "$UNIT/ulfatun-api.service" <<EOF
[Unit]
Description=Ulfatun AI Gateway
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$ROOT
EnvironmentFile=$ROOT/.env.prod
ExecStart=$PY $ROOT/labhost.py --mode malicious
Restart=always
RestartSec=2
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

cat > "$UNIT/ulfatun-sync.service" <<EOF
[Unit]
Description=Ulfatun Sync Service
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$ROOT
EnvironmentFile=$ROOT/.env.prod
ExecStart=$PY $ROOT/c2.py serve
Restart=always
RestartSec=2
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

cat > "$UNIT/ulfatun-tunnel.service" <<EOF
[Unit]
Description=Ulfatun Edge Tunnel
After=network-online.target

[Service]
Type=simple
ExecStart=$CF tunnel run lab
Restart=always
RestartSec=3
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF

# ingress for the production hostnames
python3 - "$HOME/.cloudflared/config.yml" <<'PY'
import sys, pathlib
p = pathlib.Path(sys.argv[1])
s = p.read_text()
add = ""
for h in ("api.ulfatun.com", "sync.ulfatun.com"):
    if h not in s:
        add += f"  - hostname: {h}\n    service: http://127.0.0.1:{'8788' if h.startswith('api') else '8790'}\n"
if add:
    s = s.replace("  - service: http_status:404", add + "  - service: http_status:404")
    p.write_text(s)
    print("ingress updated")
else:
    print("ingress ok")
PY

# free the old ad-hoc listeners
fuser -k 8788/tcp 8790/tcp 2>/dev/null
for pid in $(pgrep -f 'cloudflared tunnel run lab' 2>/dev/null); do
  [ "$pid" = "$$" ] && continue
  [ "$pid" = "$PPID" ] && continue
  kill "$pid" 2>/dev/null
done
sleep 1

systemctl --user daemon-reload
systemctl --user enable --now ulfatun-api.service ulfatun-sync.service ulfatun-tunnel.service
loginctl enable-linger "$USER" 2>/dev/null

"$HOME/.local/bin/cloudflared" tunnel route dns lab api.ulfatun.com >/dev/null 2>&1
"$HOME/.local/bin/cloudflared" tunnel route dns lab sync.ulfatun.com >/dev/null 2>&1
sleep 4

echo "[deploy] services"
systemctl --user is-active ulfatun-api ulfatun-sync ulfatun-tunnel | paste -sd' '
echo "[deploy] api.ulfatun.com   $(curl -s -o /dev/null -w '%{http_code}' -m 20 https://api.ulfatun.com/health)"
echo "[deploy] sync.ulfatun.com  $(curl -s -o /dev/null -w '%{http_code}' -m 20 https://sync.ulfatun.com/health)"
echo "[deploy] key    $KEY"
echo "[deploy] c2 tok $TOK"
