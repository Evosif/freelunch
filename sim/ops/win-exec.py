#!/usr/bin/env python3
# language: python3, file: sim/ops/win-exec.py, target: Linux -> Windows 11 VM (libvirt)
"""Run commands inside the win11 libvirt guest through qemu-guest-agent.

No SSH, no port forwarding, no guest credentials. The agent runs as SYSTEM,
so Defender and Event Log queries work without elevation prompts.

Examples:
    python3 ops/win-exec.py --cmd "ver"
    python3 ops/win-exec.py --ps "Get-MpComputerStatus | Select AntivirusEnabled"
    python3 ops/win-exec.py --ps-file ops/win-audit.ps1 --timeout 300
    python3 ops/win-exec.py --upload ops/win-audit.ps1 'C:\\Users\\Ada\\win-audit.ps1'
    python3 ops/win-exec.py --ps-file 'C:\\Users\\Ada\\win-audit.ps1'
    python3 ops/win-exec.py --download 'C:\\Users\\Ada\\audit.txt' ops/audit.txt
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

DOMAIN = "win11"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
CMD = r"C:\Windows\System32\cmd.exe"
CHUNK = 512 * 1024


def agent_return(payload: dict, timeout: int = 60):
    proc = subprocess.run(
        ["virsh", "qemu-agent-command", DOMAIN, json.dumps(payload)],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or "agent call failed")
    data = json.loads(proc.stdout)
    if "error" in data:
        raise RuntimeError(data["error"].get("desc") or json.dumps(data["error"]))
    return data.get("return")


def agent(payload: dict, timeout: int = 60) -> dict:
    value = agent_return(payload, timeout)
    return value if isinstance(value, dict) else {}


def b64decode(value: str | None) -> bytes:
    return base64.b64decode(value or "")


def guest_exec(path: str, args: list[str], timeout: float) -> tuple[int, bytes, bytes]:
    pid = agent({
        "execute": "guest-exec",
        "arguments": {"path": path, "arg": args, "capture-output": True},
    })["pid"]
    deadline = time.monotonic() + timeout
    while True:
        status = agent({"execute": "guest-exec-status", "arguments": {"pid": pid}})
        if status.get("exited"):
            break
        if time.monotonic() > deadline:
            raise TimeoutError(f"guest command still running after {timeout}s (pid {pid})")
        time.sleep(0.2)
    return (
        int(status.get("exitcode", 0)),
        b64decode(status.get("out-data")),
        b64decode(status.get("err-data")),
    )


def run_ps(script: str, timeout: float) -> tuple[int, bytes, bytes]:
    # Progress records arrive as CLIXML noise on stderr in 5.1.
    script = "$ProgressPreference='SilentlyContinue';\n" + script
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    return guest_exec(POWERSHELL, [
        "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-EncodedCommand", encoded,
    ], timeout)


def run_cmd(command: str, timeout: float) -> tuple[int, bytes, bytes]:
    return guest_exec(CMD, ["/d", "/s", "/c", command], timeout)


def upload(local: Path, remote: str) -> None:
    data = local.read_bytes()
    handle = agent_return({
        "execute": "guest-file-open",
        "arguments": {"path": remote, "mode": "wb"},
    })
    try:
        for offset in range(0, len(data), CHUNK):
            agent({
                "execute": "guest-file-write",
                "arguments": {
                    "handle": handle,
                    "buf-b64": base64.b64encode(data[offset:offset + CHUNK]).decode(),
                },
            })
    finally:
        agent({"execute": "guest-file-close", "arguments": {"handle": handle}})


def download(remote: str, local: Path) -> None:
    handle = agent_return({
        "execute": "guest-file-open",
        "arguments": {"path": remote, "mode": "rb"},
    })
    chunks: list[bytes] = []
    try:
        while True:
            part = agent({
                "execute": "guest-file-read",
                "arguments": {"handle": handle, "count": CHUNK},
            })
            chunks.append(b64decode(part.get("buf-b64")))
            if part.get("eof"):
                break
    finally:
        agent({"execute": "guest-file-close", "arguments": {"handle": handle}})
    local.write_bytes(b"".join(chunks))


def main() -> int:
    ap = argparse.ArgumentParser(description="Run commands in the win11 guest via qemu-guest-agent")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--ps", help="PowerShell script text")
    src.add_argument("--ps-file", help="PowerShell script path (local file or Windows path)")
    src.add_argument("--cmd", help="cmd.exe command line")
    src.add_argument("--upload", nargs=2, metavar=("LOCAL", "REMOTE"), help="copy a file into the guest")
    src.add_argument("--download", nargs=2, metavar=("REMOTE", "LOCAL"), help="copy a file out of the guest")
    ap.add_argument("--timeout", type=float, default=120.0)
    args = ap.parse_args()

    try:
        if args.upload:
            upload(Path(args.upload[0]), args.upload[1])
            print(f"uploaded {args.upload[0]} -> {args.upload[1]}")
            return 0
        if args.download:
            download(args.download[0], Path(args.download[1]))
            print(f"downloaded {args.download[0]} -> {args.download[1]}")
            return 0
        if args.cmd:
            code, out, err = run_cmd(args.cmd, args.timeout)
        elif args.ps_file and (":" in args.ps_file or args.ps_file.startswith("\\\\")):
            # Windows path: let powershell -File keep the script's exit code.
            code, out, err = guest_exec(POWERSHELL, [
                "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", args.ps_file,
            ], args.timeout)
        else:
            script = args.ps
            if args.ps_file:
                script = Path(args.ps_file).read_text(encoding="utf-8-sig")
            code, out, err = run_ps(script or "", args.timeout)
        sys.stdout.write(out.decode("utf-8", "replace"))
        if err:
            sys.stderr.write(err.decode("utf-8", "replace"))
        return code
    except (RuntimeError, TimeoutError, OSError) as exc:
        print(f"win-exec: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
