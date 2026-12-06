#!/usr/bin/env bash
# AV surface audit for the lab payloads.
#
#   1. signature scan  — clamscan (if the DB is present)
#   2. marker audit    — the exact strings these files are built around
#   3. string surface  — printable strings in the PE (ascii + utf16)
#   4. entropy         — rough radix measure per file
#
# This is a baseline, not a verdict. The ground truth for the Windows stage
# is Defender itself: pull the detection name + action from the victim with
#   Get-MpThreat | Select ThreatName, SeverityID, IsActive, Resources
#   Get-MpThreatDetection | Select InitialDetectionTime, Resources, ActionSuccess
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"

TARGETS=(implant_win.exe implant.ps1 setup.ps1 setup.cmd setup.sh implant.py exploit/uac.ps1)
echo "== targets =="
for f in "${TARGETS[@]}"; do
  [ -f "$f" ] && echo "  $f ($(stat -c%s "$f") B)"
done
echo

if command -v clamscan >/dev/null 2>&1; then
  echo "== clamscan (signature) =="
  clamscan --quiet --no-summary "${TARGETS[@]}" 2>/dev/null && echo "  clean" || echo "  HITS above"
else
  echo "== clamscan: not installed =="
fi
echo

echo "== marker audit =="
declare -A MARK=(
  ["amsi bypass"]="amsiInitFailed|AmsiUtils|AmsiScanBuffer"
  ["encoded exec"]="EncodedCommand|FromBase64String|Invoke-Expression"
  ["download exec"]="DownloadString|Invoke-RestMethod|curl\.exe"
  ["persistence"]="CurrentVersion\\\\Run|schtasks|Win32_Process"
  ["bootstrap banner"]="bootstrap for Windows"
)
for f in "${TARGETS[@]}"; do
  [ -f "$f" ] || continue
  for name in "${!MARK[@]}"; do
    hits=$(grep -aoE "${MARK[$name]}" "$f" 2>/dev/null | sort -u | tr '\n' ' ')
    [ -n "$hits" ] && echo "  $f [$name]: $hits"
  done
done
echo

echo "== PE string surface (implant_win.exe) =="
if [ -f implant_win.exe ]; then
  echo "  ascii suspicious:"; strings -a -n 6 implant_win.exe | grep -aiE 'aman|mole|virus|defender|amsi|bypass|inject|shell|http|c2|task|result|upload|screen|persist|curl|svc\.exe' | sort -u | head -20
  echo "  utf16 suspicious:"; strings -a -el -n 6 implant_win.exe | grep -aiE 'defender|amsi|bypass|inject|shell|http|curl|svc\.exe|EncodedCommand' | sort -u | head -20
fi
echo

echo "== entropy (bytes, per 4KB blocks) =="
for f in "${TARGETS[@]}"; do
  [ -f "$f" ] || continue
  e=$(python3 - "$f" <<'PY'
import sys, math
data = open(sys.argv[1], 'rb').read()
if not data: print("0.00"); sys.exit()
blk = 0.0
for i in range(0, len(data), 4096):
    b = data[i:i+4096]
    hist = {}
    for x in b: hist[x] = hist.get(x, 0) + 1
    e = -sum((c/len(b)) * math.log2(c/len(b)) for c in hist.values())
    blk = max(blk, e)
print(f"{blk:5.2f}")
PY
)
  echo "  $f  max-block=$e bits/byte"
done
