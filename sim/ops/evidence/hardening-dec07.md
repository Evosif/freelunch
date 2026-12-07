# Hardening summary — beacon & C2 (Dec 07)

What changed in this round, why, and how it was verified.

## C2 (`sim/c2.py`)

| Change | Why | Test |
|---|---|---|
| `SESSION_KEY` from `LAB_C2_SECRET` | `/task` and `/result` were open: anyone could register sessions or forge results | no key → 403, bad key → 403, good key → 200 |
| Session TTL + cap (`LAB_C2_TTL`, `LAB_C2_MAX_SESSIONS`) | 40 anonymous requests grew sessions 8 → 48 in 1.3 s | 20 anonymous `/task` → 20×403, sessions stay 8 |
| Resend after `LAB_C2_RESEND` (90 s), max 4 attempts | a beacon that dies mid-command lost the task forever | injected stale task, sweeper reset `sent_at`, `attempts` 1→2, beacon picked it up, `done=true` |
| Chunked `/up` (`part`, `total`) | beacon refused files >24 MB | 3 MB in 3 parts, sha256 of assembled file matches source |
| `logs/c2.log` | no journald on this host, `print()` output was lost | file exists, records serve pid and every result |
| `sid` in result body | exact-match attribution instead of "oldest open task" | result posted with `sid` |

## Windows stage (`sim/implant.ps1`)

| Change | Why | Test |
|---|---|---|
| `k=` on `/task`, `/result` | matches the new C2 auth | beacon authenticated, session updates |
| Endpoint rotation per poll | one filtered host blinded the beacon | code path present (`-replace '^[^/]+//[^/]+'`), both endpoints configured |
| Repetition trigger as watchdog (5/10/20 min by tempo) | killing the beacon meant waiting for the next logon | task killed → `Start-ScheduledTask` relaunched, session fresh in 10 s; auto-relaunch test running |
| `schtasks` fallback when `Register-ScheduledTask` fails | non-admin installs silently lost the task | branch added |
| `!ps`, `!net`, `!find`, `!bg`, `!jobs`, `!log`, `!kill` | operator had to shell out for everything | `!bg ping` → pid 5880, `!jobs` running, `!kill 5880`, `!jobs` finished |
| `!info` + AV name, domain, admin flag, build number | recon was thin | `av=Windows Defender admin=True build=26300` |
| Chunked `Send-File` (6 MB parts, 512 MB ceiling) | `!get` refused anything over 24 MB | server-side chunk test passed with hash match |
| `boot.vbs` runs cached `runner.ps1` (no downloader) | encoded downloader on the command line was a free signature | task action is `wscript //B boot.vbs`, runner `-File` |

Runner hashes: v4 `39E1F94D`, v9 (this round) — see `sha256sum implant.ps1` at commit time.

## Linux stage (`sim/implant_node.mjs`)

| Change | Why | Test |
|---|---|---|
| Reads `NODE_BUILD_CACHE`, falls back to hardcoded config | rebooted beacon reported `tempo=normal cwd=/root` | after fix: `tempo=aggressive cwd=/root/proj` |
| `node-cache.sh` wrapper with exported env | cron does not inherit install-time environment | crontab: `@reboot /bin/sh "/root/.cache/proj/node-cache.sh"` |
| Lock stores `pid:starttime` | reused PID from previous boot blocked the new beacon | beacon started after clearing stale lock |
| systemd user unit + `Restart=always` when available | cron-only persistence on hosts with systemd | skipped cleanly in a container without systemd (no crash, cron still used) |
| `~/.profile` + `~/.bashrc` hook | images without cron daemon | hook present in both files |
| `k=` on `/task`, `sid` in result, `!ps` | parity with Windows | `!info` and `!ps` responded |
| Chunked upload | parity with Windows | same server test |

## Known limits after this round

- **Stage and `/pkg` remain public.** Anyone can fetch `implant.ps1` and build
  a signature from it. This is the largest remaining exposure.
- **Single C2 host and single tunnel.** Recovery is fast (3 s) but there is no
  failover.
- **Watchdog is a scheduled task.** An operator who deletes the task removes
  both persistence and recovery.
- **`!bg` state is in-memory.** Killing the beacon loses the job list, though
  the child keeps running.
- **Defender signatures on the guest are frozen** at 1.463.640.0; the clean
  scan proves current artefacts are not in that set, not that they evade
  tomorrow's.
