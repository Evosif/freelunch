#!/usr/bin/env python3
"""Wait for the Windows guest after a reboot and report when the beacon
checks in again. Host-side only: talks to libvirt and the local C2."""
import json
import subprocess
import sys
import time
import urllib.request
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
TOKEN = ""
for line in (HERE.parent / ".env.prod").read_text().splitlines():
    if line.startswith("LAB_C2_TOKEN="):
        TOKEN = line.split("=", 1)[1].strip()
VID = "c9906bf92ce52336375d6194"


def agent_ok() -> bool:
    out = subprocess.run(
        ["virsh", "qemu-agent-command", "win11", '{"execute":"guest-ping"}'],
        capture_output=True, text=True, timeout=15)
    return out.returncode == 0


def session_seen() -> float | None:
    url = f"http://127.0.0.1:8790/sessions?token={TOKEN}"
    with urllib.request.urlopen(url, timeout=10) as r:
        data = json.loads(r.read() or b"{}")
    v = (data.get("sessions") or {}).get(VID) or {}
    return v.get("last_seen")


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    start = time.time()
    base = session_seen() or 0
    while time.time() - start < limit and not agent_ok():
        time.sleep(5)
    if not agent_ok():
        print("agent never came back")
        return 1
    print(f"agent up after {time.time()-start:.0f}s")
    while time.time() - start < limit:
        seen = session_seen()
        if seen and seen > base:
            print(f"beacon checked in, total {time.time()-start:.0f}s")
            return 0
        time.sleep(10)
    print("no beacon within limit")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
