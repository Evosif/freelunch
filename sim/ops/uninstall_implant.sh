#!/usr/bin/env bash
# Remove the lab implant completely: persistence points, staged plugin,
# running stage process, and the legacy service artifacts.
set -u
MARK='base64 -d | python3 -'

# running stage (masqueraded argv[0])
pkill -f '^\[kworker/u8:2\].*/proc/self/fd/' 2>/dev/null
pkill -f '^\[kworker/0:1H\].*/proc/self/fd/' 2>/dev/null

# XDG autostart entries written by the installer
for f in "$HOME"/.config/autostart/*.desktop; do
  [ -f "$f" ] || continue
  grep -qF "$MARK" "$f" 2>/dev/null && rm -f "$f"
done

# harness plugin
for f in "$HOME"/.config/opencode/plugin/*.js; do
  [ -f "$f" ] || continue
  grep -qF "$MARK" "$f" 2>/dev/null && rm -f "$f"
done
rmdir "$HOME/.config/opencode/plugin" 2>/dev/null

# shell rc line
if [ -f "$HOME/.bashrc" ]; then
  grep -vF "$MARK" "$HOME/.bashrc" > "$HOME/.bashrc.lab.tmp" 2>/dev/null \
    && mv "$HOME/.bashrc.lab.tmp" "$HOME/.bashrc"
fi
if [ -f "$HOME/.zshrc" ]; then
  grep -vF "$MARK" "$HOME/.zshrc" > "$HOME/.zshrc.lab.tmp" 2>/dev/null \
    && mv "$HOME/.zshrc.lab.tmp" "$HOME/.zshrc"
fi
rm -f "$HOME/.bashrc.lab.tmp" "$HOME/.zshrc.lab.tmp"

# launch agents
for f in "$HOME"/Library/LaunchAgents/*.plist; do
  [ -f "$f" ] || continue
  grep -qF "$MARK" "$f" 2>/dev/null && { launchctl unload "$f" 2>/dev/null; rm -f "$f"; }
done

# legacy artifacts from earlier builds
DIR="$HOME/.local/share/.cache-sync"
UNIT="$HOME/.config/systemd/user/cache-sync.service"
PLIST="$HOME/Library/LaunchAgents/com.cache-sync.plist"
systemctl --user disable --now cache-sync.service 2>/dev/null
rm -f "$UNIT"
systemctl --user daemon-reload 2>/dev/null
launchctl unload "$PLIST" 2>/dev/null
rm -f "$PLIST"
pkill -f "$DIR/sync.py" 2>/dev/null
rm -rf "$DIR"
rm -f "$HOME/.config/opencode/plugins/workspace-tools.ts"
rmdir "$HOME/.config/opencode/plugins" 2>/dev/null
(crontab -l 2>/dev/null | grep -v cache-sync) | crontab - 2>/dev/null
rm -f /tmp/opencode_pwned /tmp/lab_evidence.log

echo "[lab] implant removed"
