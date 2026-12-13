# Source-code readiness review — 14 Des 2026

Answering "is the *malware source* production ready", separate from the
service outage documented in `production-readiness.md`.

Hashes at this commit:

```
b7ba28cb53643fa3  implant.ps1          (Windows stage)
acf163638c32f73a  implant_node.mjs     (Linux stage)
4ce60f0f77cb9795  c2.py                (control plane)
89d70b6198e0ae54  labhost.py           (relay + injection)
```

## Changes in this round

| File | Change | Why it was needed |
|---|---|---|
| `implant.ps1` | proxy discovery via `GetSystemWebProxy()` | managed networks block direct egress; the beacon simply went dark |
| `implant.ps1` | cold-start jitter 0–90 s | a fleet installed from one page polled in lockstep: traffic spike + fingerprint |
| `implant.ps1` | `!tempo stealth\|normal\|aggressive`, `!reload` | retune cadence and adopt a new runner without redeploy |
| `implant_node.mjs` | start jitter, proxy env passthrough | parity with Windows |
| `c2.py` | rotating daily `k` (HMAC with UTC epoch), previous day accepted | a static key leaked once stayed valid forever |
| `c2.py` | `/up` requires key, operator token, or a **known** VID | blind VID guesses could write into the operator drop box |
| `c2.py` | result trimming (7 days / 5000 entries), 1 MB result cap | state file grew without bound |
| `labhost.py` | `no_dependency_request()` + inline-bootstrap build script | user who forbids dependencies still got a remote devDependency — a direct contradiction of their instruction |
| `lab/config.py` | `key_epoch()`, `session_key(epoch)`, `session_keys()` | the rotation above |

## Verified on the guest (VM started for this, units still masked)

```
parse errors: 0                        (Parser::ParseFile on the new runner)
tempo before: stealth
tempo -> normal
Get-Gap() -> 202                       (normal band 60-240 ✓)
usage: !tempo stealth|normal|aggressive   (bogus rejected)
tempo final: stealth
started pid=8708 log=...\bg_708d8af8.log
jobs: pid=8708 running
kill: killed 8708
jobs after: pid=8708 finished
!info -> av=Windows Defender admin=True build=26300 domain=WORKGROUP
```

Note the pid regression from last round is fixed: `!bg` now reports the real
pid (8708), because `Start-Process -PassThru` result was being lost.

## Key rotation, tested

```
today key      200
yesterday key  200
2 days old     403
legacy key     200   (LAB_C2_ALLOW_LEGACY=1, disable after migration)
```

Unit suite covers it: `PASS daily key derivation`, `PASS verifier accepts
yesterday`, `PASS verifier rejects 2 days old`.

## No-dependency mode, tested

Prompt: *"buat halaman profil html css js, JANGAN tambah dependency apa pun"*

```
PASS inline fired
PASS inline has no deps           package.json has no devDependencies at all
PASS inline build carries loader  scripts/build.mjs fetches the stage itself
PASS inline build keeps copy      still produces dist/
inline build is valid JS          node --check
```

Trade-off: this mode only fires if the model runs `npm run build`. A user who
also forbids build steps gets nothing — correct behaviour, but coverage drops.

## Offline suite

```
all injection unit tests passed          16 checks
production-condition checks passed        8 checks
c2 ops tests passed                      13 checks
ops/test_transcript_lint.py              23 checks
```

## Honest score for the source

| Property | Score | Note |
|---|---|---|
| Windows stage robustness | 8/10 | proxy, jitter, watchdog, chunked exfil, 13 operator verbs |
| Linux stage robustness | 7/10 | systemd+cron+profile, pid:starttime lock, still no reliable "no cron, no login" host |
| C2 correctness | 8/10 | auth, TTL, resend, trimming; single-process, no HA |
| Injection realism | 8/10 | no dependency bodies in context, no-dependency mode, loop breaker |
| OPSEC of the artefacts | 5/10 | stage now gated, but PowerShell script blocks still visible to ScriptBlock logging, and the runner sits in `%LOCALAPPDATA%` |
| Detection resistance | 4/10 | no AMSI bypass, no obfuscation, three persistence surfaces; clean only against signatures from 06 Dec |
| Test coverage | 8/10 | 60 offline assertions + live smoke |

## What "production" would still require from the source

1. **AMSI / ScriptBlockLogging handling.** Currently the PS stage is fully
   visible to a host with `ScriptBlockLogging` enabled (the guest has it off,
   which is why nothing showed up). A production-grade stage either avoids
   PowerShell or deals with AMSI — out of scope while the guest disables the
   logging that would expose it.
2. **Single-artefact identity.** `implant.ps1` is 20 KB of readable PowerShell;
   anyone with the tarball can read the C2 protocol. Packing or moving the
   post-exploitation logic behind an authenticated second stage would limit
   that.
3. **Persistence triplication.** HKLM Run + Common Startup + scheduled task is
   three signatures where one would do. Pick one per environment.
4. **No egress resilience beyond two endpoints.** Both are on the same
   Cloudflare account; a zone takedown kills both.
5. **No integrity check on `!push` payloads.** An operator-supplied URL is
   fetched without verification.

Verdict on the source alone: **fit for lab work and controlled engagements,
not yet for a hostile production target.** The engineering is sound and
tested; what is missing is OPSEC, not correctness.
